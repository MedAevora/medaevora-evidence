"""Automated Persistent Browser Search (Human-Paced), XHR/DOM Extraction & Manual Export Capture."""
from __future__ import annotations

import hashlib
import random
import re
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import onboarding
from .parsers_ext import SUPPORTED_IMPORT_EXTS, parse_any_citation_file

BROWSER_ADAPTERS: dict[str, dict[str, Any]] = {
    "cochrane": {
        "name": "Cochrane CENTRAL",
        "search_url": "https://www.cochranelibrary.com/advanced-search",
        "fallback_url": "https://www.cochranelibrary.com/advanced-search/search-manager",
        "input_selectors": ["#searchText0", "input[name='searchText']", "textarea.search-manager-input", "textarea"],
        "submit_selectors": ["button#searchButton", "button.run-search", "button[type='submit']"],
        "row_selector": ".search-results-item, .search-results-list-item",
        "next_selector": "a.pagination-next-link, li.pagination-next a",
        "recovery": "在 Cochrane Library 打开 Trials，核对条数，并按订阅权限导出 RIS。",
    },
    "embase": {
        "name": "Embase",
        "search_url": "https://www.embase.com/#advancedSearch/default",
        "fallback_url": "https://www.embase.com/",
        "input_selectors": ["textarea#search-query-input", "textarea[data-testid='search-input']", "input[type='search']", "textarea"],
        "submit_selectors": ["button[data-testid='search-submit']", "button:has-text('Search')"],
        "row_selector": "[data-testid='result-item'], .result-item, tr.result-row",
        "next_selector": "button[aria-label='Next'], a[aria-label='Next']",
        "recovery": "Embase 需机构订阅：1) 若兰大无 Embase 权限，可用 PubMed + Europe PMC + OpenAlex 替代（高度覆盖）；2) 若有权限，点「浏览器手动捕获」登录后导出 RIS。",
    },
    "wos": {
        "name": "Web of Science",
        "search_url": "https://www.webofscience.com/wos/woscc/advanced-search",
        "fallback_url": "https://www.webofscience.com/wos/alldb/basic-search",
        "input_selectors": ["textarea#advancedSearchInputArea", "textarea[aria-label*='Query']", "input#search-main-box", "input[data-ta='search-criteria-input']", "textarea"],
        "submit_selectors": ["button[data-ta='run-search']", "button[data-ta='run-search-button']", "button:has-text('Search')"],
        "row_selector": "app-record, .search-results-content .data-row",
        "next_selector": "button[aria-label='Next Page'], button[aria-label='Next page'], button[data-ta='next-page'], button[data-ta='pagination-next-button'], a[rel='next']",
        "recovery": "WoS 需校内IP/WebVPN登录（webofscience.com / 兰大图书馆 WOS 入口）；若 WebVPN 下加载过慢超时，可点「浏览器手动捕获」导出 RIS，同时 OpenAlex 与 Europe PMC 已提供高覆盖。",
    },
    "scopus": {
        "name": "Scopus",
        "search_url": "https://www.scopus.com/search/form.uri?display=advanced",
        "fallback_url": "https://www.scopus.com/",
        "input_selectors": ["textarea#searchfield", "textarea[name='searchfield']", "input[data-testid='search-field-input']", "textarea"],
        "submit_selectors": ["button#advSearch", "button[data-testid='perform-search-button']", "button[type='submit']"],
        "row_selector": "tr.searchArea, li.searchResultsItem, [data-testid='results-list-item']",
        "next_selector": "button[aria-label='Next page'], a[title='Next page']",
        "recovery": "若 Scopus 弹出 Cloudflare/登录墙，点「浏览器手动捕获」过验证后导出 RIS/CSV，或使用 OpenAlex 作为免费补充。",
    },
    "cnki": {
        "name": "CNKI 中国知网",
        "search_url": "https://kns.cnki.net/kns8s/AdvSearch?type=expert",
        "fallback_url": "https://www.cnki.net/",
        "direct_simple_url": "https://www.cnki.net/",
        "pre_click": [],
        "input_selectors": ["textarea.textarea-major", "textarea#expertvalue", "#txt_SearchText", "textarea"],
        "submit_selectors": ["input.btn-search", "button.btn-search", "a.btn-search", ".search-btn", "input#btnSearch"],
        "direct_input_selectors": ["#txt_SearchText"],
        "direct_submit_selectors": [".search-btn"],
        "row_selector": "table.result-table-list tbody tr",
        "next_selector": "#PageNext, a:has-text('下一页')",
        "recovery": "在兰大 WebVPN 下可直达 kns8s 专业检索执行完整布尔检索式；若校外未开 WebVPN 触发滑块（blockPuzzle），已自动降级为知网首页简词检索。",
    },
    "wanfang": {
        "name": "万方数据",
        "search_url": "https://s.wanfangdata.com.cn/advanced-search/paper",
        "fallback_url": "https://s.wanfangdata.com.cn/",
        "pre_click": ["span.tab-item:has-text('专业检索')", "span:has-text('专业检索')"],
        "input_selectors": ["textarea.ivu-input", ".expert-search textarea", "input[placeholder*='检索']"],
        "submit_selectors": ["span.submit-btn", "button.search-btn", "button:has-text('检索')"],
        "row_selector": ".normal-list .title-area, .normal-list .list-item",
        "next_selector": "span.next, .bottom-pagination span.next, span.ctrl-btn:has-text('>'), li.ivu-page-next, a:has-text('下一页')",
        "recovery": "万方匿名IP检索会触发 `/verify?ip=anymous` 验证页；在兰大 WebVPN 下可使用「专业检索」并已修复跨页翻页采集（支持提取全量命中页）。",
    },
    "vip": {
        "name": "维普中文期刊",
        "search_url": "https://qikan.cqvip.com/Qikan/Search/Index?from=index",
        "fallback_url": "https://qikan.cqvip.com/Qikan/Search/Advance",
        "input_selectors": ["#searchKeywords", "input[placeholder*='请输入检索词']", "textarea.layui-textarea[placeholder='请输入检索式']"],
        "submit_selectors": ["button#searchBtn", "button.search-btn", "a.search-btn", "button.adv-search:has-text('检索')"],
        "row_selector": "#search-result-list dl, .article-list dl",
        "next_selector": "a.layui-laypage-next, a:has-text('下一页')",
        "recovery": "专业式需要在检索式输入框运行。普通检索模式请改用高级检索并导出 EndNote 或 RefWorks。",
    },
    "sinomed": {
        "name": "SinoMed 中国生物医学文献",
        "search_url": "https://www.sinomed.ac.cn/index.jsp",
        "fallback_url": "https://www.sinomed.ac.cn/zh/basicSearch.jsp",
        "input_selectors": ["input#searchword", "textarea#searchword", "input[name='searchword']", "textarea"],
        "submit_selectors": ["button.js-btn", "button#submitButton", "input#searchBtn", "button:has-text('检索')"],
        "row_selector": ".result-list li, .article-item, table.result tr",
        "next_selector": "a:has-text('下一页')",
        "recovery": "SinoMed 校外直连提交检索会直接跳转 login.do，必须先登录兰大 WebVPN 走校内 IP 代理；若无 WebVPN 会话，可用 PubMed + 万方 + 知网联合替代。",
    },
    "yiigle": {
        "name": "中华医学期刊全文数据库",
        "search_url": "https://www.yiigle.com/index",
        "fallback_url": "https://www.yiigle.com/",
        "input_selectors": ["input.el-input__inner[placeholder*='标题']", "input.el-input__inner", "input[type='text']"],
        "submit_selectors": ["button.s_search_btn", "button:has-text('检索')", "button:has-text('搜索')"],
        "row_selector": ".s_searchResult_li",
        "next_selector": "button.btn-next, a:has-text('下一页')",
        "recovery": "中华医学期刊已修复隐藏输入框与 `.s_searchResult_li` 结果采集；如需全文下载，请点「浏览器手动捕获」登录机构账号后导出。",
    },
    "epistemonikos": {
        "name": "Epistemonikos (循证系统评价库)",
        "search_url": "https://www.epistemonikos.org/en/advanced_search",
        "fallback_url": "https://www.epistemonikos.org/en/advanced_search",
        "pre_click": ["a[data-target='#advanced_search_collapse'][aria-expanded='false']", "a:has-text('Show search editor')"],
        "input_selectors": ["textarea[ng-model='built_query']"],
        "submit_selectors": ["button[ng-click='_search()']"],
        "row_selector": "a[href*='/documents/']",
        "next_selector": "a.next, a[rel='next']",
        "recovery": "Epistemonikos 云端防火墙 (CloudFront 403) 常拦截服务器/容器 IP：请在本机常用浏览器访问检索并导出 RIS 后上传，或直接使用已采集的 PubMed / OpenAlex / Europe PMC（系统评价与原始研究已高覆盖）。",
    },
    "chictr": {
        "name": "ChiCTR 中国临床试验注册中心",
        "search_url": "https://www.chictr.org.cn/searchproj.html",
        "fallback_url": "https://www.chictr.org.cn/",
        "input_selectors": ["input#topic", "input#sciName", "input[type='text']"],
        "submit_selectors": ["div#handle-search", "button:has-text('搜索')"],
        "row_selector": "table tbody tr, .table-list tr, .proj-item",
        "next_selector": "a:has-text('下一页'), .el-pagination .btn-next",
        "recovery": "遇到站点拒绝时，请在官方页面手动查询，或使用 WHO ICTRP 查找已注册项目，再导入核对后的题录。",
    },
    "scholar": {
        "name": "Google Scholar (学术与灰色文献补充)",
        "search_url": "https://scholar.google.com/",
        "fallback_url": "https://scholar.google.com/",
        "input_selectors": ["input[name='q']", "#gs_hdr_tsi"],
        "submit_selectors": ["button#gs_hdr_tsb", "button[type='submit']"],
        "row_selector": ".gs_r.gs_or.gs_scl",
        "next_selector": "a:has-text('Next'), a:has-text('下一页')",
        "recovery": "Google Scholar 容易触发人机验证，若出现验证请点「浏览器手动捕获」人工勾选即可继续。",
    },
}

_ACTIVE_JOBS: dict[str, dict[str, Any]] = {}
_CANCEL_EVENTS: dict[str, threading.Event] = {}
_JOBS_LOCK = threading.Lock()


def get_browser_job_status(job_key: str) -> dict[str, Any]:
    with _JOBS_LOCK:
        return dict(_ACTIVE_JOBS.get(job_key, {"status": "IDLE"}))


def cancel_browser_job(job_key: str) -> dict[str, Any]:
    with _JOBS_LOCK:
        ev = _CANCEL_EVENTS.setdefault(job_key, threading.Event())
        ev.set()
        if job_key in _ACTIVE_JOBS and _ACTIVE_JOBS[job_key].get("status") == "RUNNING":
            _ACTIVE_JOBS[job_key]["message"] = "正在中断任务并关闭浏览器标签页..."
    return {"cancelled": True, "job_key": job_key}


def cancel_project_jobs(project_id: str) -> int:
    count = 0
    with _JOBS_LOCK:
        for k, cur in list(_ACTIVE_JOBS.items()):
            if k.startswith(f"{project_id}:"):
                ev = _CANCEL_EVENTS.setdefault(k, threading.Event())
                ev.set()
                if cur.get("status") == "RUNNING":
                    cur["message"] = "正在中断任务并释放浏览器标签页..."
                count += 1
    return count


def _clean_browser_text(val: Any, max_len: int = 15000) -> str:
    s = str(val or "")
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]", "", s)
    s = "".join(c for c in s if not (0xD800 <= ord(c) <= 0xDFFF))
    return re.sub(r"\s+", " ", s).strip()[:max_len]


def _make_rec(db: str, title: str, authors: str = "", journal: str = "", year: str = "", abstract: str = "", doi: str = "", url: str = "", idx: int = 0) -> dict[str, Any]:
    title_c = _clean_browser_text(title, 1000)
    yr_m = re.search(r"(19\d{2}|20\d{2})", str(year or ""))
    yr_s = yr_m.group(1) if yr_m else ""
    doi_c = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", _clean_browser_text(doi, 256).lower()).strip()
    h = hashlib.sha256(f"{db}|{title_c.casefold()}|{yr_s}".encode("utf-8")).hexdigest()[:16]
    return {
        "database": db,
        "id": doi_c or f"web-{db}-{h}",
        "title": title_c,
        "authors": _clean_browser_text(authors, 4000),
        "year": yr_s,
        "journal": _clean_browser_text(journal, 500),
        "doi": doi_c,
        "pmid": "",
        "abstract": _clean_browser_text(abstract, 15000),
        "volume": "",
        "issue": "",
        "pages": "",
        "url": _clean_browser_text(url, 1000),
        "type": "Article",
    }


def _extract_dom_records(pg: Any, db: str) -> tuple[int | None, list[dict[str, Any]]]:
    js = """(db) => {
        const out = [];
        let hits = null;
        const bodyTxt = (document.body && document.body.innerText) || '';
        const hm = bodyTxt.match(/(?:共找到|检索结果|检索到|找到|Total|Results?|About)\\s*[:：]?\\s*([0-9,]{1,10})\\s*(?:条|篇|个结果|results|records)/i)
            || bodyTxt.match(/共\\s*([0-9,]{1,10})\\s*(?:条记录|篇文献|条结果|篇|条)/);
        if (hm) hits = parseInt(hm[1].replace(/,/g, ''), 10);
        if (hits === null) {
            const epm = bodyTxt.match(/Results:\\s*\\d+\\s*[-–]\\s*\\d+\\s+of\\s+([0-9,]{1,10})/i);
            if (epm) hits = parseInt(epm[1].replace(/,/g, ''), 10);
        }

        if (db === 'cnki') {
            document.querySelectorAll('table.result-table-list tbody tr').forEach(tr => {
                const a = tr.querySelector('td.name a.fz14, td.name a');
                if (!a) return;
                out.push({
                    title: a.innerText,
                    authors: tr.querySelector('td.author')?.innerText || '',
                    journal: tr.querySelector('td.source')?.innerText || '',
                    year: tr.querySelector('td.date')?.innerText || '',
                    url: a.href || ''
                });
            });
        } else if (db === 'cochrane') {
            document.querySelectorAll('.search-results-item, .search-results-list-item').forEach(el => {
                const a = el.querySelector('h3 a[href*="/central/"], .result-title a[href*="/central/"]');
                if (!a) return;
                out.push({
                    title: a.innerText,
                    authors: el.querySelector('.search-result-authors')?.innerText || '',
                    year: el.querySelector('.search-result-date')?.innerText || '',
                    abstract: el.querySelector('.search-result-abstract, p')?.innerText || '',
                    url: a.href || ''
                });
            });
        } else if (db === 'scholar') {
            document.querySelectorAll('.gs_r.gs_or.gs_scl').forEach(el => {
                const a = el.querySelector('.gs_rt a');
                const title = el.querySelector('.gs_rt')?.innerText || '';
                if (!title) return;
                const meta = el.querySelector('.gs_a')?.innerText || '';
                const ym = meta.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                out.push({title, authors: meta.split('-')[0] || '', journal: meta, year: ym ? ym[1] : '', abstract: el.querySelector('.gs_rs')?.innerText || '', url: a?.href || ''});
            });
        } else if (db === 'epistemonikos') {
            const seenHref = new Set();
            document.querySelectorAll('a[href*="/documents/"]').forEach(a => {
                const href = a.href || '';
                if (!a.getClientRects().length || !href || href.includes('/ris/') || href.includes('/referred') || seenHref.has(href)) return;
                const title = (a.innerText || '').trim();
                if (!title || title.length < 6) return;
                seenHref.add(href);
                const card = a.closest('.row, .search-result, .document-item, article, li') || a.parentElement?.parentElement;
                const txt = (card && card.innerText) || title;
                const ym = txt.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                out.push({title, authors: card?.querySelector('.authors, .author')?.innerText || '', journal: 'Epistemonikos', year: ym ? ym[1] : '', abstract: card?.querySelector('.abstract, p')?.innerText || '', url: href});
            });
        } else if (db === 'yiigle') {
            document.querySelectorAll('.s_searchResult_li').forEach(el => {
                const topEl = el.querySelector('.s_searchResult_li_top');
                const a = el.querySelector('.s_searchResult_li_top a, a');
                const title = (topEl?.innerText || a?.innerText || '').trim();
                if (!title || title.length < 4) return;
                const meta = el.querySelector('.s_searchResult_li_author')?.innerText || '';
                const txt = el.innerText || '';
                const ym = txt.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                out.push({title, authors: meta, journal: meta, year: ym ? ym[1] : '', abstract: el.querySelector('.s_searchResult_li_abstract, [class*="abstract"]')?.innerText || '', url: a?.href || ''});
            });
        } else if (db === 'vip') {
            document.querySelectorAll('#search-result-list dl, .article-list dl, .simple-list dl, #remark dl').forEach(el => {
                const a = el.querySelector('a[href*="/Qikan/Article/Detail"], dt a, a');
                const title = (a?.innerText || '').trim();
                if (!title || title.length < 4) return;
                const txt = el.innerText || '';
                const ym = txt.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                out.push({title, authors: el.querySelector('.author, [class*="author"]')?.innerText || '', journal: el.querySelector('.journal, [class*="source"]')?.innerText || '', year: ym ? ym[1] : '', url: a?.href || ''});
            });
        } else if (db === 'wanfang') {
            const areas = document.querySelectorAll('.normal-list .title-area');
            if (areas.length) {
                areas.forEach(ta => {
                    const rawTitle = (ta.innerText || '').trim().replace(/^\\d+\\s*[.、]\\s*/, '');
                    if (!rawTitle || rawTitle.length < 4) return;
                    const card = ta.closest('.normal-list') || ta.parentElement;
                    const txt = (card && card.innerText) || rawTitle;
                    const ym = txt.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                    const a = ta.querySelector('a') || ta.closest('a');
                    out.push({
                        title: rawTitle,
                        authors: card?.querySelector('.author-area, .author, [class*="author"]')?.innerText || '',
                        journal: card?.querySelector('.source, .periodical, [class*="journal"]')?.innerText || '',
                        year: ym ? ym[1] : '',
                        abstract: card?.querySelector('.abstract-area, .summary, [class*="abstract"]')?.innerText || '',
                        url: a?.href || ''
                    });
                });
            } else {
                document.querySelectorAll('.normal-list .list-item, .search-list .item').forEach(el => {
                    const a = el.querySelector('a.title, .title a, a');
                    const title = (el.querySelector('.title')?.innerText || a?.innerText || '').trim();
                    if (!title || title.length < 4) return;
                    const txt = el.innerText || '';
                    const ym = txt.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                    out.push({title, year: ym ? ym[1] : '', url: a?.href || ''});
                });
            }
        } else if (db === 'sinomed') {
            document.querySelectorAll('.right-wztxt, .result-list li, .article-item, table.result tr').forEach(el => {
                const a = el.querySelector('a[href*="detail"], a[href*="article"], a');
                const title = (a?.innerText || '').trim();
                if (!title || title.length < 4) return;
                const box = el.closest('li, tr, div') || el;
                const txt = (box && box.innerText) || title;
                const ym = txt.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                out.push({title, journal: 'SinoMed', year: ym ? ym[1] : '', url: a?.href || ''});
            });
        } else if (db === 'chictr') {
            document.querySelectorAll('table tbody tr').forEach(tr => {
                const tds = tr.querySelectorAll('td');
                if (tds.length < 3) return;
                const a = tr.querySelector('a');
                const title = (a?.innerText || tds[2]?.innerText || '').trim();
                if (!title || title.length < 4) return;
                const txt = tr.innerText || '';
                const ym = txt.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                out.push({title, journal: 'ChiCTR', year: ym ? ym[1] : '', url: a?.href || ''});
            });
        } else if (db === 'wos') {
            if (hits === null) {
                const cntEl = document.querySelector('[data-ta="search-results-count"], .brand-blue, h1 .title');
                const m = (cntEl?.innerText || '').replace(/,/g, '').match(/\\d+/);
                if (m) hits = parseInt(m[0], 10);
            }
            document.querySelectorAll('app-record, .data-row').forEach(el => {
                const a = el.querySelector('a[data-ta="summary-record-title-link"], app-summary-title a, a[href*="/full-record/"], a.title, h3 a, .title-link');
                const title = (a?.innerText || el.querySelector('.title, app-summary-title')?.innerText || '').trim();
                if (!title || title.length < 4) return;
                const txt = el.innerText || '';
                const au = el.querySelector('[data-ta="summary-authors"], app-summary-authors, .authors')?.innerText || '';
                const jr = el.querySelector('[data-ta="summary-source-title"], .source-title, .journal')?.innerText || '';
                const ym = txt.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                const dm = txt.match(/10\\.\\d{4,9}\\/[^\\s"<>]+/);
                out.push({title, authors: au, journal: jr, year: ym ? ym[1] : '', doi: dm ? dm[0] : '', url: a?.href || ''});
            });
        } else {
            const cands = document.querySelectorAll('.normal-list .list-item, .article-list dl, .search-result-item, app-record, li.searchResultsItem, [data-testid="result-item"], .result-list li, .list-item');
            cands.forEach(el => {
                const a = el.querySelector('a.title, .title a, h3 a, h4 a, .name a, dt a, a');
                const title = (el.querySelector('.title, h3, h4, .article-title')?.innerText || a?.innerText || '').trim();
                if (!title || title.length < 4) return;
                const txt = el.innerText || '';
                const au = el.querySelector('.author, .authors, [class*="author"]')?.innerText || '';
                const jr = el.querySelector('.periodical, .journal, .source, [class*="source"], [class*="journal"]')?.innerText || '';
                const abs = el.querySelector('.abstract, .summary, [class*="abstract"]')?.innerText || '';
                const ym = txt.match(/\\b(19\\d{2}|20\\d{2})\\b/);
                const dm = txt.match(/10\\.\\d{4,9}\\/[^\\s"<>]+/);
                out.push({title, authors: au, journal: jr, year: ym ? ym[1] : '', abstract: abs, doi: dm ? dm[0] : '', url: a?.href || ''});
            });
        }
        return {hits, items: out};
    }"""
    try:
        res = pg.evaluate(js, db)
        hits = res.get("hits")
        recs = [
            _make_rec(
                db,
                it.get("title", ""),
                it.get("authors", ""),
                it.get("journal", ""),
                it.get("year", ""),
                it.get("abstract", ""),
                it.get("doi", ""),
                it.get("url", ""),
                idx,
            )
            for idx, it in enumerate(res.get("items") or [], 1)
            if (it.get("title") or "").strip()
        ]
        return hits, recs
    except Exception:
        return None, []


def _parse_xhr_json(db: str, data: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(data, dict):
        return out
    lists: list[list[Any]] = []
    for k in ("data", "list", "rows", "items", "records", "results", "hits", "SearchResult"):
        v = data.get(k)
        if isinstance(v, list):
            lists.append(v)
        elif isinstance(v, dict):
            for sk in ("list", "rows", "items", "records", "resources", "data"):
                sv = v.get(sk)
                if isinstance(sv, list):
                    lists.append(sv)
    for lst in lists:
        for idx, item in enumerate(lst, 1):
            if not isinstance(item, dict):
                continue
            title = item.get("Title") or item.get("title") or item.get("articleTitle") or item.get("Name") or ""
            if isinstance(title, list):
                title = " ".join(str(x) for x in title)
            if not str(title).strip():
                continue
            authors = item.get("Creator") or item.get("Author") or item.get("authors") or item.get("author") or ""
            if isinstance(authors, list):
                authors = "; ".join(str(x) for x in authors)
            journal = item.get("PeriodicalTitle") or item.get("Journal") or item.get("journal") or item.get("Source") or ""
            if isinstance(journal, list):
                journal = " ".join(str(x) for x in journal)
            abstract = item.get("Abstract") or item.get("abstract") or item.get("Summary") or ""
            if isinstance(abstract, list):
                abstract = " ".join(str(x) for x in abstract)
            year = item.get("PublishYear") or item.get("Year") or item.get("year") or ""
            doi = item.get("DOI") or item.get("doi") or ""
            out.append(_make_rec(db, str(title), str(authors), str(journal), str(year), str(abstract), str(doi), "", idx))
    return out


def _safe_title(pg: Any) -> str:
    """Read pg.title() safely even if the page is mid-navigation / redirecting."""
    for attempt in range(2):
        try:
            return (pg.title() or "").lower()
        except Exception:
            if attempt == 0:
                try:
                    pg.wait_for_load_state("domcontentloaded", timeout=5000)
                except Exception:
                    try:
                        pg.wait_for_timeout(400)
                    except Exception:
                        pass
    return ""


def _is_webvpn_login(pg: Any) -> bool:
    u = (pg.url or "").lower()
    t = _safe_title(pg)
    return ("sso.lzu.edu.cn" in u) or ("carsi.edu.cn" in u) or ("webvpn" in u and "login" in u) or ("统一身份认证" in t)


def _is_webvpn_portal_bounce(pg: Any) -> bool:
    """Detect redirect back to WebVPN portal homepage (meaning target host isn't in university WebVPN whitelist)."""
    u = (pg.url or "").lower().rstrip("/")
    if u in ("https://webvpna.lzu.edu.cn", "https://vpn.lzu.edu.cn") or u.startswith("https://webvpna.lzu.edu.cn/#"):
        return True
    try:
        if pg.locator("#js-search2").count() > 0 and "搜索站点" in (pg.locator("#js-search2").first.get_attribute("placeholder") or ""):
            return True
    except Exception:
        pass
    return False


def _is_waf_block(pg: Any) -> bool:
    """Detect upstream CDN/WAF anti-bot blocks (403 CloudFront, 405 Aliyun WAF, Cloudflare challenge)."""
    t = _safe_title(pg)
    if any(
        x in t
        for x in (
            "just a moment",
            "verify you are human",
            "access denied",
            "405",
            "403 error",
            "the request could not be satisfied",
        )
    ):
        return True
    try:
        head = (pg.evaluate("() => (document.body && document.body.innerText || '').slice(0, 320)") or "").lower()
        if any(
            k in head
            for k in (
                "您的访问被阻断",
                "your request has been blocked",
                "access denied",
                "performing security verification",
                "the request could not be satisfied",
                "request blocked",
            )
        ):
            return True
    except Exception:
        pass
    return False


def _is_challenge_or_login(pg: Any) -> bool:
    if _is_webvpn_login(pg) or _is_waf_block(pg):
        return True
    u = (pg.url or "").lower()
    t = _safe_title(pg)
    if any(x in u for x in ("verify", "captcha", "login.do", "/sorry/")) or any(
        x in t for x in ("安全验证", "人机验证", "not a robot")
    ):
        return True
    return False


def _normalize_cnki_query(query: str) -> str:
    """Convert invalid CNKI syntax like TKA=(A OR B) into valid KNS8 syntax (TKA='A' OR TKA='B')."""
    def _repl(m: re.Match[str]) -> str:
        field = m.group(1)
        inner = m.group(2)
        parts = re.split(r"\s+(AND|OR|NOT)\s+", inner, flags=re.I)
        out_tokens = []
        for p in parts:
            up = p.strip().upper()
            if up in ("AND", "OR", "NOT"):
                out_tokens.append(up)
            elif p.strip():
                term = p.strip().strip("'\"")
                if not re.match(r"^(?:TKA|SU|TI|KY|AB)\s*=", term, flags=re.I):
                    out_tokens.append(f"{field}='{term}'")
                else:
                    out_tokens.append(term)
        return "(" + " ".join(out_tokens) + ")"

    return re.sub(r"\b(TKA|SU|TI|KY|AB)\s*=\s*\(([^()]+)\)", _repl, query, flags=re.I)


def _simplify_for_single_bar(query: str, max_terms: int = 2, keep_design: bool = False) -> str:
    """Extract 1 concise non-redundant term per Boolean AND concept group for single-bar sites (Yiigle/SinoMed/CNKI fallback)."""
    q = re.sub(r"\b(TKA|TS|TI|AB|SU|mh|M|K|R|T|A|S|J|F|U|主题|题名|关键词|摘要|全部)\s*[:=]\s*", " ", query)
    q = re.sub(r"\[[^\]]+\]|/[a-z,]+", " ", q)
    design_noise = {"随机对照试验", "随机对照研究", "随机分组", "随机", "前瞻性队列研究", "临床试验", "Meta分析", "系统评价", "randomized", "randomised", "trial", "cohort", "placebo", "control"}

    def _clean_tok(raw: str) -> str:
        t = raw.replace("(", " ").replace(")", " ").replace("'", " ").replace('"', " ").strip()
        return re.sub(r"\s+", " ", t)

    def _is_redundant(cand: str, chosen: list[str]) -> bool:
        cl = cand.lower()
        for c in chosen:
            c_low = c.lower()
            if cl == c_low or (len(c_low) >= 2 and c_low in cl) or (len(cl) >= 2 and cl in c_low):
                return True
            if len(cl) >= 2 and len(c_low) >= 2 and cl[:2] == c_low[:2] and any("\u4e00" <= ch <= "\u9fff" for ch in cl[:2]):
                return True
        return False

    def _append_design_if_needed(terms: list[str]) -> list[str]:
        if not keep_design:
            return terms
        design_tok = ""
        if re.search(r"随机对照|随机分组|\bRCT\b", q, flags=re.I):
            design_tok = "随机对照"
        elif "随机" in q:
            design_tok = "随机对照"
        elif "临床试验" in q:
            design_tok = "临床试验"
        elif re.search(r"randomi[sz]ed", q, flags=re.I):
            design_tok = "randomized"
        if design_tok and not _is_redundant(design_tok, terms):
            return [*terms, design_tok]
        return terms

    # 1. If query has Boolean AND concept groups, pick 1 representative term from distinct clinical groups (skipping study-design groups).
    if re.search(r"\bAND\b", q, flags=re.I):
        groups = re.split(r"\s+\bAND\b\s+", q, flags=re.I)
        picked_groups: list[list[str]] = []
        for grp in groups:
            alts = [_clean_tok(a) for a in re.split(r"\s+\bOR\b\s+", grp, flags=re.I)]
            alts = [a for a in alts if len(a) >= 2 and a.lower() not in design_noise and a not in design_noise]
            if alts:
                alts.sort(key=lambda x: (len(x) > 14, len(x)))
                picked_groups.append(alts)
        # Prefer P (first group) + I (last non-design group) when 3+ concept groups exist so narrow modifiers don't kill recall
        ordered_groups = [picked_groups[0], picked_groups[-1]] if len(picked_groups) >= 3 else picked_groups[:max_terms]
        picked: list[str] = []
        for alts in ordered_groups:
            chosen_alt = next((a for a in alts if not _is_redundant(a, picked)), "")
            if chosen_alt:
                picked.append(chosen_alt)
            if len(picked) >= max_terms:
                break
        if picked:
            return " ".join(_append_design_if_needed(picked))[:100]

    # 2. Space-separated or OR-only queries: drop study-design noise & overlapping prefixes, keep top 2..3 high-signal concepts.
    tokens = [_clean_tok(p) for p in re.split(r"\s+|\b(?:AND|OR|NOT)\b", q) if p.strip()]
    uniq: list[str] = []
    for t in tokens:
        if len(t) < 2 or t in design_noise or t.lower() in design_noise:
            continue
        if _is_redundant(t, uniq):
            continue
        uniq.append(t)
        if len(uniq) >= max_terms:
            break
    # If space-separated query had e.g. disease + mechanism + intervention, pick disease (first) + intervention (last non-design) when len>=3
    if not uniq and tokens:
        uniq = [t for t in tokens if len(t) >= 2][:max_terms]
    return " ".join(_append_design_if_needed(uniq))[:100]


def _first_visible(pg: Any, selectors: list[str], require_editable: bool = False) -> Any:
    """Return first actually visible (and editable if input) locator across selectors, skipping hidden DOM copies."""
    for sel in selectors:
        try:
            locs = pg.locator(sel)
            cnt = min(locs.count(), 12)
            for i in range(cnt):
                cand = locs.nth(i)
                try:
                    if not cand.is_visible(timeout=600):
                        continue
                    if require_editable:
                        if cand.get_attribute("readonly") is not None or not cand.is_editable(timeout=400):
                            continue
                    return cand
                except Exception:
                    continue
        except Exception:
            continue
    return None


def _human_mouse_move(pg: Any, loc: Any) -> None:
    """Move mouse smoothly in randomized curved steps into target element's bounding box."""
    try:
        box = loc.bounding_box()
        if box and box["width"] > 2 and box["height"] > 2:
            tx = box["x"] + box["width"] * random.uniform(0.30, 0.72)
            ty = box["y"] + box["height"] * random.uniform(0.28, 0.72)
            pg.mouse.move(tx, ty, steps=random.randint(8, 14))
            pg.wait_for_timeout(random.randint(120, 260))
    except Exception:
        pass


def _human_fill_and_submit(pg: Any, loc: Any, text: str, submit_selectors: list[str]) -> bool:
    """Interact like a real researcher: smooth mouse move, natural focus/clear, human-paced keystrokes, reading pause & submit."""
    loc.scroll_into_view_if_needed()
    pg.wait_for_timeout(random.randint(320, 580))
    _human_mouse_move(pg, loc)
    try:
        loc.hover()
        pg.wait_for_timeout(random.randint(180, 360))
    except Exception:
        pass
    loc.click()
    pg.wait_for_timeout(random.randint(250, 450))
    mod = "Meta" if __import__("platform").system() == "Darwin" else "Control"
    pg.keyboard.press(f"{mod}+A")
    pg.wait_for_timeout(random.randint(120, 240))
    pg.keyboard.press("Backspace")
    pg.wait_for_timeout(random.randint(250, 480))

    if len(text) <= 120:
        loc.press_sequentially(text, delay=random.randint(35, 78))
    else:
        for i in range(0, len(text), 45):
            loc.press_sequentially(text[i : i + 45], delay=random.randint(24, 52))
            pg.wait_for_timeout(random.randint(180, 420))

    # Realistic reading/review pause before moving mouse to submit button
    pg.wait_for_timeout(random.randint(800, 1500))
    btn = _first_visible(pg, submit_selectors, require_editable=False)
    if btn is not None:
        try:
            _human_mouse_move(pg, btn)
            btn.hover()
            pg.wait_for_timeout(random.randint(240, 480))
            btn.click()
            return True
        except Exception:
            pass
    tag = loc.evaluate("e => e.tagName")
    if tag != "TEXTAREA":
        pg.keyboard.press("Enter")
        return True
    return False


def _try_maximize_page_size(pg: Any, db: str) -> None:
    """Increase results-per-page (e.g. 20 -> 50/100) when available to reduce pagination roundtrips."""
    try:
        if db == "vip":
            btn = _first_visible(pg, [".page-view a:has-text('100')", ".page-view a:has-text('50')"], require_editable=False)
            if btn is not None:
                _human_mouse_move(pg, btn)
                btn.click()
                pg.wait_for_timeout(random.randint(2000, 3000))
        elif db == "cnki":
            per = _first_visible(pg, ["#perPageDiv a:has-text('50')", "#perPageDiv li[data-val='50'] a", "#perPageDiv li:has-text('50')"], require_editable=False)
            if per is not None:
                per.click()
                pg.wait_for_timeout(random.randint(1800, 2600))
        elif db == "wanfang":
            trig = _first_visible(pg, [".topCtrlBar .ivu-select-selection", ".topCtrlBar span:has-text('显示 20 条')"], require_editable=False)
            if trig is not None:
                trig.click()
                pg.wait_for_timeout(500)
                opt = _first_visible(pg, [".ivu-select-dropdown-list li:has-text('50')", ".ivu-select-item:has-text('50')"], require_editable=False)
                if opt is not None:
                    opt.click()
                    pg.wait_for_timeout(random.randint(1800, 2800))
    except Exception:
        pass


def _public_search_page(pg, adapter):
    allowed = {
        urlsplit(adapter[key]).hostname
        for key in ("search_url", "fallback_url", "direct_simple_url")
        if adapter.get(key)
    }
    current = urlsplit(pg.url)
    return current.scheme == "https" and current.hostname in allowed and not _is_challenge_or_login(pg)


def _choose_public_search_box(pg, adapter, choose):
    """Pass labels of visible public search fields, never values or page contents."""
    if not _public_search_page(pg, adapter):
        return None
    url = pg.url
    fields = pg.locator("input[type=search], [role=searchbox], input[type=text], input:not([type]), textarea")
    choices = {}
    for i in range(min(fields.count(), 24)):
        field = fields.nth(i)
        try:
            if not field.is_visible() or not field.is_editable(timeout=400):
                continue
            labels = [field.get_attribute(key, timeout=400) or ""
                      for key in ("type", "role", "aria-label", "placeholder", "name")]
            label = " ".join(labels)
            if re.search(r"password|login|email|otp|captcha|验证|口令|密码|登录", label, re.I):
                continue
            if not re.search(r"search|query|keyword|检索|搜索|关键词|\bq\b", label, re.I):
                continue
            choices[i] = (field, label[:150])
        except Exception:
            continue
    if not choices:
        return None
    picked = choose([{"id": i, "label": label} for i, (_, label) in choices.items()])
    if type(picked) is not int or picked not in choices or pg.url != url or _is_challenge_or_login(pg):
        return None
    field, label = choices[picked]
    live_label = " ".join(field.get_attribute(key, timeout=400) or ""
                         for key in ("type", "role", "aria-label", "placeholder", "name"))
    return field if live_label[:150] == label and field.is_editable(timeout=400) else None


def _choose_public_result_rows(pg, db, adapter, choose):
    """Offer bounded groups of public citation titles and read only the selected group."""
    if not _public_search_page(pg, adapter):
        return []
    url = pg.url
    groups = []
    selectors = ("main article", "main li", "main tr", "[role=main] [role=listitem]",
                 "article", "[data-testid*=result]", "section [role=listitem]")
    for selector in selectors:
        rows = pg.locator(selector).evaluate_all("""elements => elements.slice(0, 45).flatMap(row => {
          const link = row.querySelector("h2 a, h3 a, a.title, a");
          if (!link || !link.getClientRects().length || link.origin !== location.origin) return [];
          const title = link.innerText.trim();
          return title.length >= 18 ? [{title: title.slice(0, 300), url: link.href}] : [];
        })""")
        if len(rows) >= 2 and rows not in groups:
            groups.append(rows)
    if not groups:
        return []
    picked = choose([{"id": i, "titles": [row["title"] for row in rows[:4]], "count": len(rows)}
                     for i, rows in enumerate(groups)], "results")
    if type(picked) is not int or not 0 <= picked < len(groups) or pg.url != url or not _public_search_page(pg, adapter):
        return []
    return [_make_rec(db, row["title"], url=row["url"], idx=i)
            for i, row in enumerate(groups[picked], 1)]


def run_browser_search_sync(
    project_dir: Path,
    db: str,
    query: str,
    max_records: int = 200,
    on_imported: Any = None,
    wait_login_sec: int = 60,
    manual_assist: bool = False,
    cancel_event: threading.Event | None = None,
    on_assistance: Any = None,
    choose_search_box: Any = None,
) -> dict[str, Any]:
    if db not in BROWSER_ADAPTERS:
        raise ValueError(f"{db} 不支持浏览器适配器")
    adapter = BROWSER_ADAPTERS[db]
    job_key = f"{project_dir.name}:{db}"
    download_dir = project_dir / "imports" / db
    download_dir.mkdir(parents=True, exist_ok=True)

    with _JOBS_LOCK:
        ev = cancel_event if cancel_event is not None else threading.Event()
        _CANCEL_EVENTS[job_key] = ev
        _ACTIVE_JOBS[job_key] = {
            "status": "RUNNING",
            "db": db,
            "name": adapter["name"],
            "downloaded_files": [],
            "imported_count": 0,
            "hits": None,
            "recovery": adapter.get("recovery", ""),
            "message": f"正在打开 {adapter['name']}...",
        }

    def _task(ctx: Any) -> dict[str, Any]:
        captured_recs: dict[str, dict[str, Any]] = {}
        files_captured: list[str] = []
        observed_hits: int | None = None
        stop_reason = ""
        vip_simple = db == "vip" and not re.search(r"[=+*()]", query)

        assist_remaining = float(min(15, max(0, wait_login_sec))) if on_assistance else 0.0

        def wait_for_help(page, message, ready):
            nonlocal assist_remaining
            if assist_remaining < 0.1 or ev.is_set() or page.is_closed():
                return
            begin = time.monotonic()
            deadline = begin + assist_remaining
            page.bring_to_front()
            on_assistance(message, assist_remaining)
            try:
                while not page.is_closed() and not ev.is_set():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or ready():
                        return
                    page.wait_for_timeout(min(350, remaining * 1000))
            finally:
                assist_remaining = max(0.0, deadline - time.monotonic())
                on_assistance("", 0)

        def _add_recs(recs: list[dict[str, Any]], *, from_export=False) -> None:
            for r in recs:
                if db == "cochrane" and not from_export:
                    if "/central/" not in (r.get("url") or "").lower():
                        continue
                k = r.get("doi") or r.get("title") or r.get("id")
                if k and k not in captured_recs:
                    captured_recs[k] = r

        def handle_dl(dl):
            fname = dl.suggested_filename or f"{db}_{int(time.time())}.ris"
            dest = download_dir / f"{int(time.time())}_{fname}"
            dl.save_as(str(dest))
            files_captured.append(dest.name)
            if dest.suffix.lower() in SUPPORTED_IMPORT_EXTS:
                try:
                    recs = parse_any_citation_file(dest, db=db)
                    _add_recs(recs, from_export=True)
                    if on_imported:
                        on_imported(db, recs, len(recs), dest.name)
                    with _JOBS_LOCK:
                        _ACTIVE_JOBS[job_key]["imported_count"] = len(captured_recs)
                        _ACTIVE_JOBS[job_key]["downloaded_files"] = list(files_captured)
                        _ACTIVE_JOBS[job_key]["message"] = f"已自动捕获导出文件 {dest.name}（+{len(recs)} 篇）！"
                except Exception:
                    pass

        xhr_armed = False
        spawned_pages: list[Any] = []

        def handle_resp(resp):
            if not xhr_armed:
                return
            try:
                ru = resp.url.lower()
                if any(skip in ru for skip in ("getselectedtopics", "geteditorsrecommendation", "userinfo", "affiche", "advertisment")):
                    return
                ct = (resp.headers.get("content-type") or "").lower()
                if "application/json" in ct and resp.status == 200:
                    if any(k in ru for k in ("search", "query", "article", "paper", "list")):
                        recs = _parse_xhr_json(db, resp.json())
                        if recs:
                            _add_recs(recs)
            except Exception:
                pass

        def handle_new_page(new_p):
            spawned_pages.append(new_p)
            new_p.on("download", handle_dl)
            new_p.on("response", handle_resp)
            if on_assistance:
                new_p.on("popup", handle_new_page)

        if ev.is_set():
            with _JOBS_LOCK:
                _ACTIVE_JOBS[job_key].update(status="CANCELLED", message="任务已取消")
            return {"status": "CANCELLED", "records": [], "hits": None}
        pg = ctx.new_page()
        pg.on("download", handle_dl)
        pg.on("response", handle_resp)
        if on_assistance:
            pg.on("popup", handle_new_page)
        else:
            ctx.on("page", handle_new_page)
        result_pg = pg
        try:
            # Always preserve the adapter's exact search path even when WebVPN is active!
            # Wait: never replace `/advanced-search/paper` or `/kns8s/AdvSearch?type=expert` with bare `/` from db_urls!
            vpn_search = onboarding.to_webvpn_url(adapter["search_url"])
            vpn_fallback = onboarding.to_webvpn_url(adapter["fallback_url"])
            saved_url = onboarding.resolve_db_url(db)
            if db in onboarding._FREE_NO_VPN_DBS:
                target_url = adapter["search_url"]
            elif "webvpn" in vpn_search.lower():
                target_url = vpn_search
            elif "/https/" in saved_url.lower() or "ezproxy" in saved_url.lower():
                target_url = saved_url
            else:
                target_url = adapter["search_url"]
            goto_timeout = 45000 if db == "wos" else 35000
            try:
                pg.goto(target_url, wait_until="domcontentloaded", timeout=goto_timeout)
            except Exception as goto_err:
                try:
                    pg.goto(vpn_fallback, wait_until="domcontentloaded", timeout=goto_timeout)
                except Exception:
                    msg = f"{adapter['name']} 页面加载超时或网络不可达（{type(goto_err).__name__}）。解决方案：{adapter.get('recovery', '')}"
                    with _JOBS_LOCK:
                        _ACTIVE_JOBS[job_key].update(status="TIMEOUT", message=msg)
                    return {"status": "TIMEOUT", "count": 0, "hits": None, "records": [], "message": msg}
            pg.bring_to_front()
            pg.wait_for_timeout(random.randint(1500, 2400))

            # If WebVPN bounced back to portal homepage (unsupported/unwhitelisted host like Scopus/Embase),
            # STOP BEFORE filling any input so we NEVER type a search query into WebVPN's portal bar (#js-search2)!
            if _is_webvpn_portal_bounce(pg):
                if db in ("cnki", "wanfang", "vip", "sinomed", "yiigle") and not manual_assist:
                    direct_target = adapter.get("direct_simple_url") or adapter["search_url"]
                    try:
                        pg.goto(direct_target, wait_until="domcontentloaded", timeout=30000)
                        pg.wait_for_timeout(random.randint(1200, 1800))
                    except Exception:
                        pass
                if _is_webvpn_portal_bounce(pg):
                    msg = f"{adapter['name']} 未加入当前学校 WebVPN 代理白名单（跳转回 WebVPN 门户页），已安全跳过以免误填搜索框。解决方案：{adapter.get('recovery', '')}"
                    with _JOBS_LOCK:
                        _ACTIVE_JOBS[job_key].update(status="UNSUPPORTED_BY_WEBVPN", message=msg)
                    return {"status": "UNSUPPORTED_BY_WEBVPN", "count": 0, "hits": None, "records": [], "message": msg}

            # If routed through WebVPN login for a public-searchable site, fall back smoothly to direct URL!
            if _is_webvpn_login(pg) and db in ("cochrane", "epistemonikos", "chictr", "scholar", "yiigle", "vip", "cnki", "wanfang", "sinomed"):
                direct_target = adapter.get("direct_simple_url") or adapter["search_url"]
                try:
                    pg.goto(direct_target, wait_until="domcontentloaded", timeout=30000)
                    pg.wait_for_timeout(random.randint(1200, 1800))
                except Exception:
                    pass

            if _is_challenge_or_login(pg):
                # CNKI kns8s/AdvSearch often blocks off-campus with blockPuzzle -> fallback cleanly to www.cnki.net!
                if db == "cnki" and adapter.get("direct_simple_url") and not manual_assist:
                    try:
                        pg.goto(adapter["direct_simple_url"], wait_until="domcontentloaded", timeout=30000)
                        pg.wait_for_timeout(random.randint(1400, 2000))
                    except Exception:
                        pass
                if _is_challenge_or_login(pg):
                    was_webvpn = _is_webvpn_login(pg)
                    was_waf = _is_waf_block(pg) and not was_webvpn
                    if on_assistance and not was_waf:
                        wait_for_help(pg, "请在数据库标签页完成登录或人机验证",
                                      lambda: not _is_challenge_or_login(pg))
                    elif (wait_login_sec > 0 or manual_assist) and not was_waf:
                        with _JOBS_LOCK:
                            _ACTIVE_JOBS[job_key]["message"] = f"{adapter['name']} 需要机构登录或安全验证，请在浏览器完成（等待 {wait_login_sec}s）..."
                        deadline = time.monotonic() + wait_login_sec
                        while time.monotonic() < deadline and _is_challenge_or_login(pg):
                            if ev.is_set():
                                break
                            pg.wait_for_timeout(500)
                    if ev.is_set():
                        msg = f"{adapter['name']} 已被用户手动中断并释放标签页。"
                        with _JOBS_LOCK:
                            _ACTIVE_JOBS[job_key].update(status="CANCELLED", message=msg)
                        return {"status": "CANCELLED", "count": 0, "hits": None, "records": [], "message": msg}
                    if _is_challenge_or_login(pg) and not manual_assist:
                        status_code = "WAF_BLOCKED" if _is_waf_block(pg) else "NEEDS_LOGIN_OR_CAPTCHA"
                        if status_code == "WAF_BLOCKED":
                            msg = f"{adapter['name']} 触发站方反爬防火墙（403/405/Cloudflare 拦截）。解决方案：{adapter.get('recovery', '')}"
                        else:
                            msg = f"{adapter['name']} 停留在登录/验证页。解决方案：{adapter.get('recovery', '')}"
                        with _JOBS_LOCK:
                            _ACTIVE_JOBS[job_key].update(status=status_code, message=msg)
                        return {
                            "status": status_code,
                            "needs_webvpn_login": was_webvpn,
                            "count": 0,
                            "hits": None,
                            "records": [],
                            "message": msg,
                        }

            # Open the provider's advanced-query tab unless already at the direct search URL.
            is_direct_cnki = db == "cnki" and "www.cnki.net" in (pg.url or "").lower()
            if not is_direct_cnki:
                pre_loc = _first_visible(pg, adapter.get("pre_click", []), require_editable=False)
                if pre_loc is not None:
                    try:
                        pre_loc.hover()
                        pg.wait_for_timeout(random.randint(180, 320))
                        pre_loc.click()
                        pg.wait_for_timeout(random.randint(700, 1200))
                    except Exception:
                        pass

            # Keep simple keyword extraction ONLY for single-bar/non-boolean boxes (Yiigle/ChiCTR/VIP Index/SinoMed Index/CNKI direct fallback).
            # Cochrane, Epistemonikos, CNKI WebVPN expert, and Wanfang expert receive full Boolean queries!
            use_simple = db in ("yiigle", "chictr", "sinomed") or is_direct_cnki
            if use_simple:
                q_to_use = _simplify_for_single_bar(query, keep_design=is_direct_cnki)
            elif db == "cnki":
                q_to_use = _normalize_cnki_query(query)
            else:
                q_to_use = query
            in_sels = adapter.get("direct_input_selectors") if is_direct_cnki else adapter["input_selectors"]
            sub_sels = adapter.get("direct_submit_selectors") if is_direct_cnki else adapter["submit_selectors"]

            if db == "vip" and not vip_simple:
                in_sels = ["textarea.layui-textarea[placeholder='请输入检索式']"]
            if ev.is_set():
                with _JOBS_LOCK:
                    _ACTIVE_JOBS[job_key].update(status="CANCELLED", message="任务已取消")
                return {"status": "CANCELLED", "records": [], "hits": None}
            if q_to_use.strip():
                xhr_armed = True
                in_loc = _first_visible(pg, in_sels, require_editable=True)
                if in_loc is None and choose_search_box and not ev.is_set() and (db != "vip" or vip_simple):
                    in_loc = _choose_public_search_box(pg, adapter, choose_search_box)
                if in_loc is None and on_assistance:
                    wait_for_help(pg, "检索框尚未出现。可等待加载，或手动填写并提交检索",
                                  lambda: bool(captured_recs or _first_visible(pg, in_sels, require_editable=True)))
                    in_loc = None if captured_recs else _first_visible(pg, in_sels, require_editable=True)
                    if spawned_pages and not spawned_pages[-1].is_closed():
                        result_pg = spawned_pages[-1]
                        in_loc = None
                if db == "vip" and not vip_simple and in_loc is None and not captured_recs and not manual_assist:
                    detail = "当前页面没有发现检索式输入框。已保留维普专业式，请打开高级检索并导出题录。"
                    with _JOBS_LOCK:
                        _ACTIVE_JOBS[job_key].update(status="NEEDS_MANUAL_EXPORT", message=detail)
                    return {"status": "NEEDS_MANUAL_EXPORT", "records": [], "hits": None, "used_query": None, "detail": detail}
                if in_loc is not None and not ev.is_set():
                    before_cnt = len(spawned_pages)
                    if db == "epistemonikos":
                        in_loc.fill(q_to_use)
                        search_button = _first_visible(pg, sub_sels, require_editable=False)
                        if search_button is None:
                            raise ValueError("Epistemonikos 检索按钮未出现")
                        search_button.click(timeout=4000)
                    elif db == "scholar":
                        in_loc.fill(q_to_use)
                        if in_loc.input_value() != q_to_use:
                            raise ValueError("Google 学术检索式被截断，请缩短后重试")
                        in_loc.press("Enter")
                    else:
                        _human_fill_and_submit(pg, in_loc, q_to_use, sub_sels)
                    pg.wait_for_timeout(random.randint(3600, 5200))
                    if len(spawned_pages) > before_cnt and not spawned_pages[-1].is_closed():
                        result_pg = spawned_pages[-1]
                        try:
                            result_pg.wait_for_load_state("domcontentloaded", timeout=15000)
                            result_pg.wait_for_timeout(1800)
                        except Exception:
                            pass
                    if db == "wanfang" and not manual_assist:
                        try:
                            result_pg.wait_for_selector(".normal-list .title-area, .normal-list .list-item", timeout=7500)
                        except Exception:
                            pass
                    elif db == "wos" and not manual_assist:
                        try:
                            result_pg.wait_for_selector("app-record, .data-row", timeout=12000)
                            result_pg.evaluate("window.scrollBy(0, 900)")
                            result_pg.wait_for_timeout(1200)
                            result_pg.evaluate("window.scrollBy(0, 900)")
                            result_pg.wait_for_timeout(900)
                        except Exception:
                            pass

            if manual_assist:
                with _JOBS_LOCK:
                    _ACTIVE_JOBS[job_key]["message"] = f"已慢速填入检索式并停留在 {adapter['name']}。若出现验证请手动处理，并点击页面「导出 RIS/RefWorks」，系统将自动捕获入库（关闭标签页或点中断结束）。"
                while not pg.is_closed() and not ev.is_set():
                    pg.wait_for_timeout(600)
                if ev.is_set() and not pg.is_closed():
                    try:
                        pg.close()
                    except Exception:
                        pass
                recs_list = list(captured_recs.values())[:max_records]
                status = "CANCELLED" if ev.is_set() else ("DONE" if recs_list else "CANCELLED")
                with _JOBS_LOCK:
                    _ACTIVE_JOBS[job_key].update(status=status, imported_count=len(recs_list), message=f"{adapter['name']} {'已中断停止' if ev.is_set() else '手动捕获完成'}，已入库 {len(recs_list)} 篇。")
                return {"status": status, "count": len(recs_list), "records": recs_list}

            try:
                result_pg.wait_for_load_state("domcontentloaded", timeout=8000)
            except Exception:
                pass
            if _is_challenge_or_login(result_pg):
                was_webvpn = _is_webvpn_login(result_pg)
                # Off-campus CNKI / AdvSearch challenge after submit? Try www.cnki.net simple search!
                if db == "cnki" and not is_direct_cnki and adapter.get("direct_simple_url"):
                    pg.goto(adapter["direct_simple_url"], wait_until="domcontentloaded", timeout=25000)
                    pg.wait_for_timeout(1500)
                    in_loc2 = _first_visible(pg, adapter["direct_input_selectors"], require_editable=True)
                    if in_loc2 is not None:
                        _human_fill_and_submit(pg, in_loc2, _simplify_for_single_bar(query, keep_design=True), adapter["direct_submit_selectors"])
                        pg.wait_for_timeout(3500)
                        result_pg = spawned_pages[-1] if spawned_pages and not spawned_pages[-1].is_closed() else pg
                try:
                    result_pg.wait_for_load_state("domcontentloaded", timeout=8000)
                except Exception:
                    pass
                if on_assistance and _is_challenge_or_login(result_pg) and not _is_waf_block(result_pg):
                    wait_for_help(result_pg, "请完成提交后的登录或人机验证",
                                  lambda: not _is_challenge_or_login(result_pg))
                if _is_challenge_or_login(result_pg):
                    status_code = "WAF_BLOCKED" if _is_waf_block(result_pg) else "NEEDS_LOGIN_OR_CAPTCHA"
                    if status_code == "WAF_BLOCKED":
                        msg = f"{adapter['name']} 提交后触发站方防火墙拦截（{(result_pg.url or '')[:60]}）。解决方案：{adapter.get('recovery', '')}"
                    else:
                        msg = f"{adapter['name']} 提交后跳转登录/安全验证（{(result_pg.url or '')[:60]}）。解决方案：{adapter.get('recovery', '')}"
                    with _JOBS_LOCK:
                        _ACTIVE_JOBS[job_key].update(status=status_code, message=msg)
                    return {
                        "status": status_code,
                        "needs_webvpn_login": was_webvpn,
                        "count": 0,
                        "hits": None,
                        "records": [],
                        "message": msg,
                    }

            if db == "cochrane" and not ev.is_set() and not result_pg.is_closed():
                trials = _first_visible(result_pg, ["[role='tab']:has-text('Trials')", "a[href*='/search'][href*='trial']:has-text('Trials')"], require_editable=False)
                if trials is not None and trials.get_attribute("aria-selected") != "true":
                    try:
                        trials.click(timeout=3500)
                        result_pg.wait_for_selector("a[href*='/central/']", timeout=5000)
                    except Exception:
                        pass
                # Counts from other result tabs cannot be assigned to CENTRAL.
                observed_hits = None
            if on_assistance and not captured_recs and not ev.is_set():
                def results_ready():
                    nonlocal observed_hits
                    hits, rows = _extract_dom_records(result_pg, db)
                    if hits is not None and db != "cochrane":
                        observed_hits = hits
                    _add_recs(rows)
                    return bool(captured_recs) or observed_hits == 0

                if not results_ready():
                    wait_for_help(result_pg, "结果尚未加载。可协助提交检索或导出题录", results_ready)
            if not result_pg.is_closed() and not ev.is_set():
                _try_maximize_page_size(result_pg, db)

            for page_num in range(1, 11):
                if ev.is_set() or result_pg.is_closed():
                    break
                before_cnt = len(captured_recs)
                hits, dom_recs = _extract_dom_records(result_pg, db)
                if hits is not None and observed_hits is None and db != "cochrane":
                    observed_hits = hits
                if dom_recs:
                    _add_recs(dom_recs)
                with _JOBS_LOCK:
                    _ACTIVE_JOBS[job_key]["imported_count"] = len(captured_recs)
                    _ACTIVE_JOBS[job_key]["hits"] = observed_hits
                    _ACTIVE_JOBS[job_key]["message"] = f"{adapter['name']} 第 {page_num} 页已采集 {len(captured_recs)} 篇（总命中 {observed_hits if observed_hits is not None else '未知'}）..."
                if len(captured_recs) >= max_records or (page_num > 1 and len(captured_recs) == before_cnt):
                    break
                nxt_sel = adapter.get("next_selector")
                if not nxt_sel:
                    break
                try:
                    nxt = _first_visible(result_pg, [nxt_sel], require_editable=False)
                    if nxt is not None and nxt.is_enabled():
                        nxt.hover()
                        result_pg.wait_for_timeout(random.randint(300, 600))
                        old_rows = {r.get("url") or r.get("title") for r in dom_recs}
                        nxt.click(timeout=4000)
                        for _ in range(20):
                            if ev.is_set():
                                break
                            result_pg.wait_for_timeout(400)
                            _, visible = _extract_dom_records(result_pg, db)
                            if any((r.get("url") or r.get("title")) not in old_rows for r in visible):
                                break
                        else:
                            stop_reason = f"第 {page_num} 页后未检测到新题录，建议从数据库批量导出。"
                            break
                    else:
                        stop_reason = f"已检查 {page_num} 页，页面未显示可用下一页。"
                        break
                except Exception:
                    stop_reason = f"第 {page_num} 页后翻页失败，建议从数据库批量导出。"
                    break

            if (not captured_recs and observed_hits != 0 and choose_search_box
                    and not ev.is_set() and not result_pg.is_closed()):
                try:
                    adapted = _choose_public_result_rows(result_pg, db, adapter, choose_search_box)
                    if adapted:
                        # Generic result recovery provides citation titles, with total coverage unknown.
                        observed_hits = None
                        _add_recs(adapted)
                except Exception:
                    pass
            recs_list = list(captured_recs.values())[:max_records]
            if recs_list and on_imported:
                on_imported(db, recs_list, observed_hits, files_captured[0] if files_captured else None)

            status = "CANCELLED" if ev.is_set() else ("DONE" if recs_list else "NEEDS_MANUAL_EXPORT")
            msg = (
                f"{adapter['name']} 已被用户中断，已保留并入库中断前采集的 {len(recs_list)} 篇。"
                if ev.is_set()
                else (
                    f"{adapter['name']} 自动检索完成：共采集 {len(recs_list)} 篇（网页命中 {observed_hits if observed_hits is not None else '—'}）。"
                    if recs_list
                    else f"{adapter['name']} 未自动采到结果。解决方案：{adapter.get('recovery', '')}"
                )
            )
            with _JOBS_LOCK:
                _ACTIVE_JOBS[job_key].update(status=status, imported_count=len(recs_list), hits=observed_hits, downloaded_files=files_captured, message=msg)
            detail = stop_reason
            if db == "cochrane":
                detail = "仅采集可识别的 CENTRAL 记录。请在 Trials 中核对总数并导出补齐。 " + detail
            elif db == "vip" and vip_simple:
                detail = "普通框的匹配规则由维普站点决定。精确组配请使用高级检索后导出。 " + detail
            return {"status": status, "count": len(recs_list), "hits": observed_hits, "records": recs_list,
                    "message": msg, "used_query": q_to_use, "detail": detail, "files": files_captured}
        finally:
            try:
                if on_assistance:
                    pg.remove_listener("popup", handle_new_page)
                else:
                    ctx.remove_listener("page", handle_new_page)
            except Exception:
                pass
            if not manual_assist or ev.is_set():
                for extra in list(spawned_pages):
                    try:
                        if not extra.is_closed():
                            extra.close()
                    except Exception:
                        pass
                try:
                    if not pg.is_closed():
                        pg.close()
                except Exception:
                    pass

    return onboarding.run_in_browser_session(_task, timeout=600.0 if manual_assist else 240.0)


def launch_browser_search(
    project_dir: Path,
    db: str,
    query: str,
    max_records: int = 200,
    on_imported: Any = None,
    manual_assist: bool = False,
) -> dict[str, Any]:
    job_key = f"{project_dir.name}:{db}"
    with _JOBS_LOCK:
        cur = _ACTIVE_JOBS.get(job_key)
        if cur and cur.get("status") == "RUNNING":
            return {"started": False, **cur}

    def _bg():
        try:
            run_browser_search_sync(project_dir, db, query, max_records=max_records, on_imported=on_imported, manual_assist=manual_assist)
        except Exception as exc:
            with _JOBS_LOCK:
                _ACTIVE_JOBS[job_key] = {"status": "ERROR", "db": db, "message": f"浏览器检索异常：{exc}"}

    threading.Thread(target=_bg, daemon=True).start()
    return {"started": True, "status": "RUNNING", "db": db, "message": f"已启动 {BROWSER_ADAPTERS[db]['name']}（{'人工导出捕获模式' if manual_assist else '拟人慢速自动检索'}）..."}
