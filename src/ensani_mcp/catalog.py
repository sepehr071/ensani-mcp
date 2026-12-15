"""Ensani humanities bibliography and journal archives."""

import re
from typing import Annotated, Literal

from pydantic import Field

from .http import SITE, ApiError
from .parse import clean, number, term, text
from .parse import page as read_page
from .registry import tool

Record = Annotated[int, Field(ge=1, le=999999999, description="Numeric record ID from an Ensani result.")]
Page = Annotated[int, Field(ge=1, le=2000, description="One-based results page.")]
Limit = Annotated[int, Field(ge=1, le=20, description="Maximum records to show.")]


def _id(link, prefix):
    if link and (match := re.match(prefix + r"([0-9]+)(?:/|$)", link.get("href", ""))):
        return int(match[1])
    return None


def _links(node, selector, prefix):
    return [{"id": key, "name": text(a)} for a in node.select(selector) if (key := _id(a, prefix))]


def _details(item, heading):
    title = clean(" ".join(heading.find_all(string=True, recursive=False)))
    issue = item.select_one(".journal a")
    pages = text(item, ".page-number, .pageNumber")
    return {
        "title": title or text(heading),
        "rank": text(heading, ".scientific-rank").strip("()"),
        "authors": _links(item, ".authors a", "/fa/article/author/"),
        "issue_id": _id(issue, "/fa/article/journal-number/"),
        "issue": text(issue),
        "pages": pages.split(":")[-1].strip(),
        "doi": text(item, ".doi a"),
        "tags": _links(item, ".tags a", "/fa/tag/"),
    }


def _listing(doc, page, limit):
    papers = []
    for item in doc.select("article.article-item"):
        link = item.select_one("h2.heading a[href]")
        if key := _id(link, "/fa/article/"):
            papers.append({"id": key, "url": SITE + link["href"], **_details(item, link)})
        if len(papers) == limit:
            break
    if not papers and not doc.select_one(".list-view .empty"):
        raise ApiError("No readable Ensani article list. Check the ID or page.")
    summary = text(doc, ".grid-summary, .summary")
    first = re.search(r"نمایش\s+([\d,٬]+)\s+تا", summary)
    active = number(text(doc, ".pagination .active"))
    if (first and number(first[1]) != (page - 1) * 20 + 1) or (active is not None and active != page):
        raise ApiError("Ensani returned a different page. Check the requested page.")
    total = number(summary.split("از کل")[-1]) if "از کل" in summary else None
    more = doc.select_one(f'a[data-page="{page}"]')
    return {"page": page, "total": total, "next_page": page + 1 if more else None, "articles": papers}


@tool("Search Ensani humanities articles")
async def ens_search(
    query: Annotated[
        str, Field(min_length=1, max_length=150, description="Persian words in article titles, e.g. هوش مصنوعی.")
    ],
    sort: Literal["relevance", "date"] = "relevance",
    page: Page = 1,
    limit: Limit = 8,
) -> dict:
    """Search Persian humanities article titles and return IDs, authors, journal issues and subject tags."""
    doc = await read_page(
        "/fa/article",
        {
            "ArticleSearch[title]": term(query).replace(" ", "-"),
            "ArticleSearch[sortBy]": sort,
            "page": page if page > 1 else None,
        },
    )
    return _listing(doc, page, limit)


@tool("Read an Ensani article record")
async def ens_article(
    article: Record,
    abstract_chars: Annotated[
        int, Field(ge=0, le=1000, description="Maximum public abstract characters to show. Use zero for metadata only.")
    ] = 360,
) -> dict:
    """Read article metadata, DOI, subject tags and the beginning of a public abstract."""
    path = f"/fa/article/{article}"
    doc = await read_page(path)
    heading = doc.select_one(".article-item h1")
    if not heading:
        raise ApiError("No Ensani article record. Use an article ID from ens_search.")
    item = heading.find_parent(class_="article-item")
    section = next((h for h in doc.select("h3.block-header") if text(h) == "چکیده"), None)
    abstract = section.find_next_sibling(string=True) if section else None
    return {
        "id": article,
        "url": SITE + path,
        **_details(item, heading),
        "abstract_excerpt": clean(abstract or "")[:abstract_chars],
    }


@tool("Browse an Ensani author")
async def ens_author(
    author: Record, sort: Literal["date", "mostViewed"] = "date", page: Page = 1, limit: Limit = 8
) -> dict:
    """List Ensani publications for one author, by date or view count."""
    doc = await read_page(
        f"/fa/article/author/{author}", {"ArticleSearch[sortBy]": sort, "page": page if page > 1 else None}
    )
    return {"author": text(doc, "h1"), **_listing(doc, page, limit)}


@tool("Browse an Ensani subject")
async def ens_tag(tag: Record, page: Page = 1, limit: Limit = 8) -> dict:
    """Find articles linked to a subject tag returned by ens_article or ens_search."""
    doc = await read_page(f"/fa/tag/{tag}", {"page": page if page > 1 else None})
    return {"tag": text(doc, "h1"), **_listing(doc, page, limit)}


@tool("Browse an Ensani issue")
async def ens_issue(issue: Record, limit: Limit = 20) -> dict:
    """List the articles in an Ensani journal issue and return its journal ID."""
    doc = await read_page(f"/fa/article/journal-number/{issue}")
    return {
        "issue": text(doc, "h1 + .detail-block"),
        "journal": text(doc, "h1"),
        "journal_id": _id(doc.select_one("h1 a"), "/fa/article/journal/"),
        **_listing(doc, 1, limit),
    }


@tool("Explore an Ensani journal")
async def ens_journal(
    journal: Record,
    offset: Annotated[int, Field(ge=0, le=5000, description="Number of issues to skip in the archive.")] = 0,
    limit: Limit = 10,
) -> dict:
    """Read publication details and issue IDs for an Ensani journal."""
    doc = await read_page(f"/fa/article/journal/{journal}")
    info = {}
    for label in doc.select("table.detail-view .tr-label"):
        key = text(label)
        info[key.lower().rstrip(":")] = text(label.parent).removeprefix(key).strip()
    issues = _links(doc, 'a[href^="/fa/article/journal-number/"]', "/fa/article/journal-number/")
    if not text(doc, "h1") or not (issues or info):
        raise ApiError("No Ensani journal found. Use a journal ID from ens_issue.")
    return {
        "journal": text(doc, "h1"),
        "publisher": info.get("ناشر"),
        "frequency": info.get("دوره انتشار"),
        "issn": info.get("issn"),
        "e_issn": info.get("e-issn"),
        "issue_count": len(issues),
        "issues": issues[offset : offset + limit],
    }
