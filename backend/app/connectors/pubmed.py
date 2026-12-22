"""NCBI PubMed E-utilities connector with a small offline snapshot of real citations."""

from __future__ import annotations

import re
from xml.etree import ElementTree

import httpx

from app.schemas import PubMedCitation

# Real articles, metadata checked against PubMed on 2026-12-21.
CURATED_PUBMED: list[tuple[list[str], PubMedCitation]] = [
    (
        ["copd", "emphysema", "pulmonary", "exacerbation", "eosinophil"],
        PubMedCitation(
            pmid="37272521",
            title="Dupilumab for COPD with Type 2 Inflammation Indicated by Eosinophil Counts",
            journal="The New England Journal of Medicine",
            pub_date="2023 Jul 20",
            authors=["Bhatt SP", "Rabe KF", "Hanania NA"],
            url="https://pubmed.ncbi.nlm.nih.gov/37272521/",
            relevance_note="Dupilumab trial in COPD with raised blood eosinophils.",
            source="curated_public_snapshot",
        ),
    ),
    (
        ["copd", "respiratory", "acoustic", "monitoring"],
        PubMedCitation(
            pmid="36856433",
            title=(
                "Global Initiative for Chronic Obstructive Lung Disease 2023 Report: GOLD "
                "Executive Summary"
            ),
            journal="American Journal of Respiratory and Critical Care Medicine",
            pub_date="2023 Apr 1",
            authors=["Agustí A", "Celli BR", "Criner GJ"],
            url="https://pubmed.ncbi.nlm.nih.gov/36856433/",
            relevance_note="Executive summary of the GOLD 2023 COPD report.",
            source="curated_public_snapshot",
        ),
    ),
    (
        ["nsclc", "lung cancer", "egfr", "adenocarcinoma"],
        PubMedCitation(
            pmid="38828946",
            title="Osimertinib after Chemoradiotherapy in Stage III EGFR-Mutated NSCLC",
            journal="The New England Journal of Medicine",
            pub_date="2024 Aug 15",
            authors=["Lu S", "Kato T", "Dong X"],
            url="https://pubmed.ncbi.nlm.nih.gov/38828946/",
            relevance_note="Osimertinib after chemoradiotherapy in stage III EGFR-mutated NSCLC.",
            source="curated_public_snapshot",
        ),
    ),
    (
        ["diabetes", "diabetic retinopathy", "retinopathy", "hba1c", "npdr"],
        PubMedCitation(
            pmid="34351414",
            title=(
                "Evaluation of Intravitreal Aflibercept for the Treatment of Severe "
                "Nonproliferative Diabetic Retinopathy: Results From the PANORAMA Randomized Clinical Trial"
            ),
            journal="JAMA Ophthalmology",
            pub_date="2021 Sep 1",
            authors=["Brown DM", "Wykoff CC", "Boyer D"],
            url="https://pubmed.ncbi.nlm.nih.gov/34351414/",
            relevance_note="Aflibercept trial in severe nonproliferative diabetic retinopathy.",
            source="curated_public_snapshot",
        ),
    ),
    (
        ["heart failure", "hfref", "lvef", "kidney", "ckd"],
        PubMedCitation(
            pmid="33040613",
            title=(
                "Efficacy of Dapagliflozin on Renal Function and Outcomes in Patients With "
                "Heart Failure With Reduced Ejection Fraction: Results of DAPA-HF"
            ),
            journal="Circulation",
            pub_date="2021 Jan 26",
            authors=["Jhund PS", "Solomon SD", "Docherty KF"],
            url="https://pubmed.ncbi.nlm.nih.gov/33040613/",
            relevance_note="Renal function and outcomes with dapagliflozin in HFrEF.",
            source="curated_public_snapshot",
        ),
    ),
    (
        ["asthma", "pediatric", "rhinitis", "feno"],
        PubMedCitation(
            pmid="34879449",
            title="Dupilumab in Children with Uncontrolled Moderate-to-Severe Asthma",
            journal="The New England Journal of Medicine",
            pub_date="2021 Dec 9",
            authors=["Bacharier LB", "Maspero JF", "Katelaris CH"],
            url="https://pubmed.ncbi.nlm.nih.gov/34879449/",
            relevance_note="Dupilumab trial in children with moderate-to-severe asthma.",
            source="curated_public_snapshot",
        ),
    ),
]


class PubMedClient:
    """Async client for NCBI PubMed E-utilities with curated offline fallback."""

    SEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    SUMMARY_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
    FETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

    def __init__(self, timeout_seconds: float = 8.0) -> None:
        self.timeout_seconds = timeout_seconds

    async def search_evidence(
        self,
        query: str,
        max_results: int = 3,
        use_live_api: bool = False,
        broader_query: str | None = None,
    ) -> list[PubMedCitation]:
        """Search PubMed, retrying with `broader_query` when the specific query finds nothing."""
        if use_live_api:
            try:
                for candidate in filter(None, (query, broader_query)):
                    live = await self._fetch_live(query=candidate, max_results=max_results)
                    if live:
                        return live
            except Exception:
                pass
        return self._search_curated(query=query, max_results=max_results)

    async def _fetch_live(self, query: str, max_results: int) -> list[PubMedCitation]:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            search_resp = await client.get(
                self.SEARCH_URL,
                params={
                    "db": "pubmed",
                    "term": query,
                    "retmax": max_results,
                    "sort": "relevance",
                    "retmode": "json",
                },
            )
            search_resp.raise_for_status()
            id_list: list[str] = search_resp.json().get("esearchresult", {}).get("idlist", [])
            if not id_list:
                return []
            sum_resp = await client.get(
                self.SUMMARY_URL,
                params={"db": "pubmed", "id": ",".join(id_list), "retmode": "json"},
            )
            sum_resp.raise_for_status()
            result_map = sum_resp.json().get("result", {})
            abstracts = await self._fetch_abstracts(client, id_list)

        citations: list[PubMedCitation] = []
        for pmid in id_list:
            if not re.match(r"^\d+$", pmid):
                continue
            item = result_map.get(pmid, {})
            title = str(item.get("title", "")).strip()
            if not title:
                continue
            authors = [a.get("name", "") for a in item.get("authors", [])[:3] if a.get("name")]
            citations.append(
                PubMedCitation(
                    pmid=pmid,
                    title=title,
                    journal=str(item.get("fulljournalname") or item.get("source") or "PubMed"),
                    pub_date=str(item.get("pubdate") or "Unknown"),
                    authors=authors or ["PubMed Authors"],
                    url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    relevance_note=f"Retrieved live from PubMed E-utilities for query: {query[:80]}",
                    source="live_api",
                    abstract=abstracts.get(pmid, ""),
                )
            )
        return citations[:max_results]

    async def _fetch_abstracts(self, client: httpx.AsyncClient, pmids: list[str]) -> dict[str, str]:
        """Return abstracts by PMID. Citations stay usable without them, so errors are not fatal."""
        try:
            resp = await client.get(
                self.FETCH_URL, params={"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"}
            )
            resp.raise_for_status()
            root = ElementTree.fromstring(resp.content)
        except (httpx.HTTPError, ElementTree.ParseError):
            return {}
        abstracts: dict[str, str] = {}
        for article in root.iter("PubmedArticle"):
            pmid = article.findtext("MedlineCitation/PMID", default="")
            sections = article.findall("MedlineCitation/Article/Abstract/AbstractText")
            abstracts[pmid] = " ".join(" ".join("".join(s.itertext()).split()) for s in sections)
        return abstracts

    def _search_curated(self, query: str, max_results: int) -> list[PubMedCitation]:
        low_q = query.lower()
        scored: list[tuple[int, PubMedCitation]] = []
        for keywords, citation in CURATED_PUBMED:
            score = sum(1 for kw in keywords if kw in low_q)
            if score > 0:
                scored.append((score, citation))
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            return [item[1] for item in CURATED_PUBMED[:max_results]]
        return [citation for _, citation in scored[:max_results]]
