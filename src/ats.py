"""Fetch and normalise job postings from public ATS job-board APIs.

Only official, public, unauthenticated job-board endpoints are used
(the same JSON the companies' own career pages load).
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

PROVIDERS = ("greenhouse", "lever", "ashby", "workable", "smartrecruiters", "recruitee")
UA = "ats-jobs-actor/1.0 (+https://fireflyai.xyz)"
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"(?i)<\s*(br|/p|/div|/li|/h[1-6])\s*/?>", "\n", s)
    s = html.unescape(_TAG.sub("", s))
    s = _WS.sub(" ", s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


def _iso(v) -> str | None:
    """Anything date-like -> ISO-8601 UTC string."""
    if v in (None, ""):
        return None
    try:
        if isinstance(v, (int, float)):
            if v > 1e11:
                v /= 1000
            return datetime.fromtimestamp(v, timezone.utc).isoformat(timespec="seconds")
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc).isoformat(timespec="seconds")
    except Exception:
        return None


def parse_company(spec: str) -> tuple[str | None, str]:
    """'greenhouse:stripe', a careers URL, or a bare slug -> (provider|None, slug)."""
    spec = spec.strip()
    if not spec:
        raise ValueError("empty company")
    m = re.match(r"^([a-z]+)\s*:\s*([^/\s:]+)$", spec, re.I)
    if m and m.group(1).lower() in PROVIDERS:
        return m.group(1).lower(), m.group(2)
    if "://" in spec or "." in spec.split("/")[0]:
        u = urlparse(spec if "://" in spec else "https://" + spec)
        host = (u.hostname or "").lower()
        parts = [p for p in u.path.split("/") if p]
        first = parts[0] if parts else ""
        if "greenhouse.io" in host:
            if first == "embed":
                m = re.search(r"for=([^&]+)", u.query)
                if m:
                    return "greenhouse", m.group(1)
            if first == "v1" and len(parts) >= 3:
                return "greenhouse", parts[2]
            if first:
                return "greenhouse", first
        if "lever.co" in host:
            if host.startswith("api") and len(parts) >= 3:
                return "lever", parts[2]
            if first:
                return "lever", first
        if "ashbyhq.com" in host:
            if host.startswith("api") and len(parts) >= 3:
                return "ashby", parts[2]
            if first:
                return "ashby", first
        if "workable.com" in host:
            if host.startswith("apply") and first and first != "api":
                return "workable", first
            sub = host.split(".")[0]
            if sub not in ("www", "apply", "jobs"):
                return "workable", sub
        if "smartrecruiters.com" in host and first:
            if first == "v1" and len(parts) >= 3:
                return "smartrecruiters", parts[2]
            return "smartrecruiters", first
        if host.endswith(".recruitee.com"):
            return "recruitee", host.split(".")[0]
        raise ValueError(f"unrecognised careers URL: {spec}")
    return None, spec


class Ats:
    def __init__(self, client: httpx.AsyncClient):
        self.c = client

    async def _json(self, url: str, **kw):
        r = await self.c.get(url, **kw)
        if r.status_code in (404, 400, 422):
            return None
        r.raise_for_status()
        return r.json()

    # --- one fetcher per provider: returns list of normalised dicts, or None if board not found
    async def greenhouse(self, slug: str):
        d = await self._json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", params={"content": "true"})
        if d is None:
            return None
        out = []
        for j in d.get("jobs", []):
            loc = (j.get("location") or {}).get("name") or ""
            out.append(dict(
                id=str(j.get("id")), title=j.get("title"), company=j.get("company_name") or slug,
                location=loc, remote=None,
                department=", ".join(x["name"] for x in j.get("departments") or [] if x.get("name")) or None,
                employmentType=None, postedAt=_iso(j.get("first_published") or j.get("updated_at")),
                updatedAt=_iso(j.get("updated_at")), url=j.get("absolute_url"), applyUrl=j.get("absolute_url"),
                salary=None, descriptionHtml=html.unescape(j.get("content") or ""),
            ))
        return out

    async def lever(self, slug: str):
        d = None
        for host in ("api.lever.co", "api.eu.lever.co"):
            d = await self._json(f"https://{host}/v0/postings/{slug}", params={"mode": "json"})
            if d:
                break
        if d is None:
            return None
        out = []
        for j in d:
            c = j.get("categories") or {}
            sal = j.get("salaryRange") or {}
            body = (j.get("description") or "") + "".join(
                f"<h3>{x.get('text','')}</h3><ul>{x.get('content','')}</ul>" for x in j.get("lists") or []
            ) + (j.get("additional") or "")
            out.append(dict(
                id=j.get("id"), title=j.get("text"), company=slug, location=c.get("location") or "",
                remote=(j.get("workplaceType") == "remote") if j.get("workplaceType") else None,
                workplaceType=(j.get("workplaceType") if j.get("workplaceType") not in (None, "unspecified") else None),
                department=c.get("team") or c.get("department"), employmentType=c.get("commitment"),
                postedAt=_iso(j.get("createdAt")), updatedAt=None, url=j.get("hostedUrl"), applyUrl=j.get("applyUrl"),
                salary=(dict(min=sal.get("min"), max=sal.get("max"), currency=sal.get("currency"), interval=sal.get("interval")) if sal else None),
                descriptionHtml=body,
            ))
        return out

    async def ashby(self, slug: str):
        d = await self._json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", params={"includeCompensation": "true"})
        if d is None:
            return None
        out = []
        for j in d.get("jobs", []):
            comp = j.get("compensation") or {}
            out.append(dict(
                id=j.get("id"), title=j.get("title"), company=slug, location=j.get("location") or "",
                remote=((j.get("workplaceType") == "Remote") if j.get("workplaceType") else j.get("isRemote")),
                workplaceType=(j.get("workplaceType") or "").lower() or None,
                department=j.get("department") or j.get("team"),
                employmentType=j.get("employmentType"), postedAt=_iso(j.get("publishedAt")), updatedAt=None,
                url=j.get("jobUrl"), applyUrl=j.get("applyUrl"),
                salary=({"summary": comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary")}
                        if (comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary")) else None),
                descriptionHtml=j.get("descriptionHtml") or "",
            ))
        return out

    async def workable(self, slug: str):
        d = await self._json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", params={"details": "true"})
        if d is None:
            return None
        out = []
        for j in d.get("jobs", []):
            loc = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
            out.append(dict(
                id=j.get("shortcode"), title=j.get("title"), company=d.get("name") or slug, location=loc,
                remote=j.get("telecommuting"), department=j.get("department"), employmentType=j.get("employment_type"),
                postedAt=_iso(j.get("published_on") or j.get("created_at")), updatedAt=None,
                url=j.get("url") or j.get("shortlink"), applyUrl=j.get("application_url"), salary=None,
                descriptionHtml=j.get("description") or "",
            ))
        return out

    async def smartrecruiters(self, slug: str, limit: int = 100000):
        out, off = [], 0
        while True:
            d = await self._json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings", params={"limit": 100, "offset": off})
            if d is None:
                return None
            for j in d.get("content", []):
                l = j.get("location") or {}
                loc = ", ".join(x for x in (l.get("city"), l.get("region"), (l.get("country") or "").upper()) if x)
                out.append(dict(
                    id=j.get("id"), title=j.get("name"), company=(j.get("company") or {}).get("name") or slug,
                    location=loc, remote=l.get("remote"), department=(j.get("department") or {}).get("label"),
                    employmentType=(j.get("typeOfEmployment") or {}).get("label"), postedAt=_iso(j.get("releasedDate")),
                    updatedAt=None, url=f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}",
                    applyUrl=f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}", salary=None, descriptionHtml="",
                ))
            off += 100
            if off >= (d.get("totalFound") or 0) or not d.get("content") or len(out) >= limit:
                break
        # an unknown company returns 200 with zero postings: treat as "not found" for auto-detect
        return out or None

    async def recruitee(self, slug: str):
        try:
            d = await self._json(f"https://{slug}.recruitee.com/api/offers/")
        except (httpx.ConnectError, httpx.HTTPStatusError, ValueError):
            return None
        if d is None:
            return None
        out = []
        for j in d.get("offers", []):
            sal = j.get("salary") or {}
            out.append(dict(
                id=str(j.get("id")), title=j.get("title"), company=j.get("company_name") or slug,
                location=j.get("location") or "", remote=j.get("remote"), department=j.get("department"),
                employmentType=j.get("employment_type_code"),
                postedAt=_iso((j.get("published_at") or j.get("created_at") or "").replace(" UTC", "+00:00").replace(" ", "T", 1) or None),
                updatedAt=None, url=j.get("careers_url"), applyUrl=j.get("careers_apply_url"),
                salary=(dict(min=sal.get("min"), max=sal.get("max"), currency=sal.get("currency"), interval=sal.get("period")) if sal.get("min") or sal.get("max") else None),
                descriptionHtml=(j.get("description") or "") + (j.get("requirements") or ""),
            ))
        return out

    async def fetch(self, spec: str) -> tuple[str, str, list[dict]]:
        """-> (provider, slug, jobs). Raises LookupError when no board is found."""
        provider, slug = parse_company(spec)
        order = [provider] if provider else list(PROVIDERS)
        slugs = [slug] if provider else list(dict.fromkeys([slug, slug.lower().replace(" ", ""), slug.lower().replace(" ", "-")]))
        for p in order:
            for s in slugs:
                jobs = await getattr(self, p)(s)
                if jobs is not None and (provider or jobs):
                    for j in jobs:
                        j["ats"] = p
                        j["companySlug"] = s
                    return p, s, jobs
        raise LookupError(f"no public job board found for '{spec}'")


_REMOTE = re.compile(r"\b(remote|anywhere|work from home|wfh|distributed)\b", re.I)


def finalize(job: dict, include_description: str) -> dict:
    """Fill derived fields and shape the description. include_description: text|html|none"""
    h = job.pop("descriptionHtml", "") or ""
    if job.get("remote") is None:
        job["remote"] = bool(_REMOTE.search(job.get("location") or "") or _REMOTE.search(job.get("title") or ""))
    if not job.get("workplaceType"):
        job["workplaceType"] = "remote" if job["remote"] else None
    if include_description == "html":
        job["description"] = h
    elif include_description == "text":
        job["description"] = strip_html(h)
    return job


def matches(job: dict, *, title_kw: list[str], exclude_kw: list[str], loc_kw: list[str], remote_only: bool, since: datetime | None) -> bool:
    t = (job.get("title") or "").lower()
    if title_kw and not any(k.lower() in t for k in title_kw):
        return False
    if exclude_kw and any(k.lower() in t for k in exclude_kw):
        return False
    if loc_kw and not any(k.lower() in (job.get("location") or "").lower() for k in loc_kw):
        return False
    if remote_only and not job.get("remote"):
        return False
    if since and job.get("postedAt"):
        if datetime.fromisoformat(job["postedAt"]) < since:
            return False
    return True
