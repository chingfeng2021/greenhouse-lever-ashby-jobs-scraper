from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
from apify import Actor

from .ats import UA, Ats, finalize, matches


def _list(v) -> list[str]:
    return [s.strip() for s in (v or []) if isinstance(s, str) and s.strip()]


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        companies = _list(inp.get("companies"))
        if not companies:
            await Actor.fail(status_message="Input 'companies' is empty. Add at least one company slug or careers URL.")
            return
        title_kw, exclude_kw, loc_kw = _list(inp.get("titleKeywords")), _list(inp.get("excludeTitleKeywords")), _list(inp.get("locationKeywords"))
        remote_only = bool(inp.get("remoteOnly"))
        days = inp.get("postedWithinDays")
        since = datetime.now(timezone.utc) - timedelta(days=int(days)) if days else None
        desc = inp.get("description") or "text"
        per_company = int(inp.get("maxJobsPerCompany") or 0)
        max_total = int(inp.get("maxJobs") or 0)

        scraped_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        total, found, missing = 0, 0, []
        sem = asyncio.Semaphore(5)
        stop = asyncio.Event()

        async with httpx.AsyncClient(timeout=40, headers={"User-Agent": UA, "Accept": "application/json"}, follow_redirects=True) as client:
            ats = Ats(client)

            async def one(spec: str) -> None:
                nonlocal total, found
                if stop.is_set():
                    return
                async with sem:
                    try:
                        provider, slug, jobs = await ats.fetch(spec)
                    except LookupError as e:
                        missing.append(spec)
                        Actor.log.warning(str(e))
                        return
                    except Exception as e:  # network trouble on one board must not kill the run
                        missing.append(spec)
                        Actor.log.warning(f"{spec}: {type(e).__name__}: {e}")
                        return
                found += 1
                keep = [j for j in (finalize(j, desc) for j in jobs) if matches(
                    j, title_kw=title_kw, exclude_kw=exclude_kw, loc_kw=loc_kw, remote_only=remote_only, since=since)]
                keep.sort(key=lambda j: j.get("postedAt") or "", reverse=True)
                if per_company:
                    keep = keep[:per_company]
                if max_total:
                    keep = keep[: max(0, max_total - total)]
                for j in keep:
                    j["scrapedAt"] = scraped_at
                if keep:
                    total += len(keep)
                    await Actor.push_data(keep)
                Actor.log.info(f"{spec} -> {provider}:{slug}: {len(jobs)} open jobs, {len(keep)} matched")
                if max_total and total >= max_total:
                    stop.set()

            await asyncio.gather(*(one(c) for c in companies))

        msg = f"{total} jobs from {found}/{len(companies)} companies"
        if missing:
            msg += f" (not found: {', '.join(missing[:10])}{'…' if len(missing) > 10 else ''})"
        await Actor.set_value("SUMMARY", {"jobs": total, "companiesFound": found, "companiesNotFound": missing})
        await Actor.set_status_message(msg)
        Actor.log.info(msg)
