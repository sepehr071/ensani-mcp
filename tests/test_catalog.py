import httpx
import pytest
from conftest import page

pytestmark = pytest.mark.anyio


async def test_search_and_author(client, api):
    api["/fa/article"] = page("search.html")
    rows = (await client.call_tool("ens_search", {"query": " هوش مصنوعی "})).structured_content
    assert dict(api.calls[0].url.params) == {"ArticleSearch[title]": "هوش-مصنوعی", "ArticleSearch[sortBy]": "relevance"}
    assert rows["total"] == 1305 and rows["next_page"] == 2
    article = rows["articles"][0]
    assert article["id"] == 619787 and article["title"] == "هوش مصنوعی در حکمرانی"
    assert article["rank"] == "مقاله پژوهشی" and article["issue_id"] == 69686
    api["/fa/article/author/287603"] = page("search.html")
    author = await client.call_tool("ens_author", {"author": article["authors"][0]["id"], "sort": "mostViewed"})
    assert not author.is_error and api.calls[-1].url.params["ArticleSearch[sortBy]"] == "mostViewed"


async def test_canonical_record_and_connected_results(client, api):
    api["/fa/article/619787"] = lambda _: httpx.Response(
        301, headers={"location": "https://ensani.ir/fa/article/619787/detail"}
    )
    api["/fa/article/619787/detail"] = page("detail.html")
    article = (await client.call_tool("ens_article", {"article": 619787, "abstract_chars": 3})).structured_content
    assert article["abstract_excerpt"] == "متن" and article["pages"] == "1 - 36" and article["doi"].startswith("10.")
    api["/fa/tag/1073"] = page("search.html")
    assert not (await client.call_tool("ens_tag", {"tag": article["tags"][0]["id"]})).is_error
    api["/fa/article/journal-number/69686"] = page("search.html")
    issue = (await client.call_tool("ens_issue", {"issue": article["issue_id"]})).structured_content
    assert issue["journal_id"] == 1894
    api["/fa/article/journal/1894"] = lambda _: httpx.Response(
        200,
        text='<body><h1>نشریه</h1><table class="detail-view"><tr><td><span class="tr-label">e-issn:</span> ۳۰۶۰-۸۲۸۷</td></tr></table><a href="/fa/article/journal-number/69686/issue">شماره</a></body>',
    )
    journal = (await client.call_tool("ens_journal", {"journal": issue["journal_id"]})).structured_content
    assert journal["e_issn"] == "3060-8287" and journal["issues"][0]["id"] == 69686


@pytest.mark.parametrize("tool", ["ens_tag", "ens_author"])
async def test_audit_preserve_query_on_slug_redirect(client, api, tool):
    if tool == "ens_tag":
        path = "/fa/tag/1073"
        args = {"tag": 1073, "page": 2}
        expected = {"page": "2"}
    else:
        path = "/fa/article/author/28"
        args = {"author": 28, "page": 2, "sort": "mostViewed"}
        expected = {"page": "2", "ArticleSearch[sortBy]": "mostViewed"}
    api[path] = lambda _: httpx.Response(301, headers={"location": path + "/title"})
    api[path + "/title"] = page("second.html")
    result = await client.call_tool(tool, args)
    assert not result.is_error and result.structured_content["page"] == 2
    assert dict(api.calls[1].url.params) == expected


async def test_audit_reject_wrong_tag_page(client, api):
    api["/fa/tag/1073"] = lambda _: httpx.Response(301, headers={"location": "/fa/tag/1073/title?page=2"})
    api["/fa/tag/1073/title"] = page("search.html")
    result = await client.call_tool("ens_tag", {"tag": 1073, "page": 2})
    assert result.is_error and "page" in result.content[0].text


async def test_empty_and_redirect_boundaries(client, api):
    api["/fa/article"] = lambda _: httpx.Response(
        200, text='<body><div class="list-view"><div class="empty">یافت نشد</div></div></body>'
    )
    assert (await client.call_tool("ens_search", {"query": "empty"})).structured_content["articles"] == []
    api["/fa/article/1"] = lambda _: httpx.Response(301, headers={"location": "/fa/article/2/other"})
    assert (await client.call_tool("ens_article", {"article": 1})).is_error
    assert len(api.calls) == 2


@pytest.mark.parametrize(
    "name,args",
    [
        ("ens_article", {"article": 0}),
        ("ens_search", {"query": " "}),
        ("ens_search", {"query": "آزمون", "page": 0}),
        ("ens_journal", {"journal": 1, "offset": -1}),
    ],
)
async def test_validation(client, api, name, args):
    assert (await client.call_tool(name, args)).is_error
    assert not api.calls
