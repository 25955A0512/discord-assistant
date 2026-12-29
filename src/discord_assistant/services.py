"""Business logic: scope isolation, idempotency and transactional polls."""

import asyncio
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .db import ChatTurn, Feedback, FormSubmission, Poll, Vote, utcnow
from .errors import ServiceError
from .schemas import ChatReply, FormList, FormResult, PollResult, Receipt


class Services:
    def __init__(self, db, provider, settings):
        self.db, self.provider, self.settings = db, provider, settings
        # Bounded striped locks; run one API worker. DB uniqueness also protects retries.
        self.locks = [asyncio.Lock() for _ in range(128)]

    def lock(self, key):
        return self.locks[hash(key) % len(self.locks)]

    async def chat(self, req):
        async with self.lock(req.scope):
            async with self.db.session() as session:
                old = await session.get(ChatTurn, req.request_id)
                if old:
                    if old.scope != req.scope or old.prompt != req.message:
                        raise ServiceError(409, "conflict", "Request ID already used.")
                    return ChatReply(reply=old.reply, mode=self.settings.chat_mode)
                cutoff = utcnow() - timedelta(days=self.settings.chat_retention_days)
                recent = (
                    await session.scalars(
                        select(ChatTurn)
                        .where(ChatTurn.scope == req.scope, ChatTurn.created_at >= cutoff)
                        .order_by(ChatTurn.created_at.desc())
                        .limit(self.settings.chat_history_turns)
                    )
                ).all()
            reply = await self.provider.answer(req.message, list(reversed(recent)))
            async with self.db.session() as session:
                session.add(
                    ChatTurn(id=req.request_id, scope=req.scope, prompt=req.message, reply=reply)
                )
            return ChatReply(reply=reply, mode=self.settings.chat_mode)

    async def reset(self, req):
        async with self.lock(req.scope), self.db.session() as session:
            await session.execute(delete(ChatTurn).where(ChatTurn.scope == req.scope))
        return {"deleted": True}

    async def prune(self):
        cutoff = utcnow() - timedelta(days=self.settings.chat_retention_days)
        async with self.db.session() as session:
            await session.execute(delete(ChatTurn).where(ChatTurn.created_at < cutoff))

    async def feedback(self, req):
        async with self.lock(req.request_id), self.db.session() as session:
            existing = await session.get(Feedback, req.request_id)
            if existing:
                if (existing.guild_id, existing.user_id, existing.content, existing.category) != (
                    req.guild_id,
                    req.user_id,
                    req.content,
                    req.category,
                ):
                    raise ServiceError(409, "conflict", "Request ID already used.")
            else:
                session.add(
                    Feedback(
                        id=req.request_id,
                        guild_id=req.guild_id,
                        user_id=req.user_id,
                        category=req.category,
                        content=req.content,
                    )
                )
        return Receipt(id=req.request_id)

    async def _poll_result(self, session, poll):
        counts = dict(
            (
                await session.execute(
                    select(Vote.option, func.count())
                    .where(Vote.poll_id == poll.id)
                    .group_by(Vote.option)
                )
            ).all()
        )
        return PollResult(
            id=poll.id,
            question=poll.question,
            option_a=poll.option_a,
            option_b=poll.option_b,
            votes_a=counts.get("a", 0),
            votes_b=counts.get("b", 0),
            closed=poll.closed,
        )

    async def _load_poll(self, session, poll_id, req):
        poll = await session.scalar(select(Poll).where(Poll.id == poll_id).with_for_update())
        if not poll or poll.guild_id != req.guild_id or poll.channel_id != req.channel_id:
            raise ServiceError(404, "poll_not_found", "Poll not found in this channel.")
        return poll

    async def create_poll(self, req):
        if req.guild_id == "0":
            raise ServiceError(400, "guild_required", "Polls are available in a server.")
        if req.option_a.casefold() == req.option_b.casefold():
            raise ServiceError(400, "same_options", "Choose two different options.")
        async with self.lock(req.request_id), self.db.session() as session:
            poll = await session.get(Poll, req.request_id)
            if poll:
                if (
                    poll.guild_id,
                    poll.channel_id,
                    poll.owner_id,
                    poll.question,
                    poll.option_a,
                    poll.option_b,
                ) != (
                    req.guild_id,
                    req.channel_id,
                    req.user_id,
                    req.question,
                    req.option_a,
                    req.option_b,
                ):
                    raise ServiceError(409, "conflict", "Request ID already used.")
            else:
                poll = Poll(
                    id=req.request_id,
                    guild_id=req.guild_id,
                    channel_id=req.channel_id,
                    owner_id=req.user_id,
                    question=req.question,
                    option_a=req.option_a,
                    option_b=req.option_b,
                    closed=False,
                )
                session.add(poll)
                await session.flush()
            return await self._poll_result(session, poll)

    async def vote(self, poll_id, req):
        async with self.lock(poll_id), self.db.session() as session:
            poll = await self._load_poll(session, poll_id, req)
            if poll.closed:
                raise ServiceError(409, "poll_closed", "This poll is closed.")
            insert = pg_insert if self.db.engine.dialect.name == "postgresql" else sqlite_insert
            stmt = insert(Vote).values(poll_id=poll_id, user_id=req.user_id, option=req.option)
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=[Vote.poll_id, Vote.user_id], set_={"option": req.option}
                )
            )
            return await self._poll_result(session, poll)

    async def close_poll(self, poll_id, req):
        async with self.lock(poll_id), self.db.session() as session:
            poll = await self._load_poll(session, poll_id, req)
            if poll.owner_id != req.user_id:
                raise ServiceError(403, "not_owner", "Only the poll creator can close it.")
            poll.closed = True
            return await self._poll_result(session, poll)

    async def save_form(self, req):
        values = [item.model_dump() for item in req.values]
        async with self.lock(req.request_id), self.db.session() as session:
            old = await session.get(FormSubmission, req.request_id)
            if old:
                if (old.scope, old.template, old.title, old.values) != (
                    req.scope,
                    req.template,
                    req.title,
                    values,
                ):
                    raise ServiceError(409, "conflict", "Request ID already used.")
            else:
                old = FormSubmission(
                    id=req.request_id,
                    scope=req.scope,
                    template=req.template,
                    title=req.title,
                    values=values,
                )
                session.add(old)
        return Receipt(id=req.request_id)

    async def list_forms(self, req):
        async with self.db.session() as session:
            rows = (
                await session.scalars(
                    select(FormSubmission)
                    .where(FormSubmission.scope == req.scope)
                    .order_by(FormSubmission.created_at.desc(), FormSubmission.id.desc())
                    .limit(10)
                )
            ).all()
        return FormList(
            submissions=[
                FormResult(
                    id=r.id,
                    template=r.template,
                    title=r.title,
                    values=r.values,
                    created_at=r.created_at.isoformat(),
                )
                for r in rows
            ]
        )

    async def delete_form(self, form_id, req):
        async with self.lock(form_id), self.db.session() as session:
            row = await session.get(FormSubmission, form_id)
            if not row or row.scope != req.scope:
                raise ServiceError(404, "form_not_found", "Form not found in your workspace.")
            await session.delete(row)
        return {"deleted": True}
