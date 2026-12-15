import pytest

pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_public_ensani_record_graph(client):
    rows = (await client.call_tool("ens_search", {"query": "هوش مصنوعی"})).structured_content
    assert rows["articles"] and rows["total"] > 10
    record = (await client.call_tool("ens_article", {"article": 619787})).structured_content
    assert record["doi"] == "10.71815/jnapa.2025.1200094" and record["abstract_excerpt"]
    author = (await client.call_tool("ens_author", {"author": record["authors"][0]["id"]})).structured_content
    assert author["articles"] and author["author"]
    subject = (await client.call_tool("ens_tag", {"tag": record["tags"][0]["id"]})).structured_content
    assert subject["articles"] and subject["tag"]
    issue = (await client.call_tool("ens_issue", {"issue": record["issue_id"]})).structured_content
    assert any(a["id"] == 619787 for a in issue["articles"])
    journal = (await client.call_tool("ens_journal", {"journal": issue["journal_id"]})).structured_content
    assert journal["issues"] and journal["e_issn"] == "3060-8287"
