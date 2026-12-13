#!/usr/bin/env python3
"""One-shot, resumable YOJ online verification runner.

Credentials are read from the process environment and never written to disk.
The runner intentionally uses one submission at a time and persists only
submission evidence in the ignored staging report.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import argparse
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import HTTPCookieProcessor, Request
from urllib.error import HTTPError, URLError
from http.cookiejar import CookieJar

if __package__:
    from .assemble_fill_in_candidates import is_assembled_candidate, requires_template_assembly
    from .yoj_http import YoJNetworkError, build_yoj_opener, classify_yoj_error, network_error, validate_yoj_url
    from .yoj_context import is_access_denied, problem_path as contextual_problem_path
else:
    from assemble_fill_in_candidates import is_assembled_candidate, requires_template_assembly
    from yoj_http import YoJNetworkError, build_yoj_opener, classify_yoj_error, network_error, validate_yoj_url
    from yoj_context import is_access_denied, problem_path as contextual_problem_path

try:
    from release_gate import candidate_paths, local_gate_reasons
except ImportError:  # pragma: no cover - supports ``import tools.online_verify``
    from tools.release_gate import candidate_paths, local_gate_reasons


ROOT = Path(os.environ.get("YOJ_ROOT", Path(__file__).resolve().parents[1])).resolve()
BASE = "http://yoj.ruc.edu.cn"
CANONICAL_REPORT_PATH = ROOT / "staging" / "online-verification.json"
REPORT_PATH = CANONICAL_REPORT_PATH
SUBMIT_INTERVAL = 15.0
POLL_INTERVAL = 3.0
POLL_LIMIT = 30
BUILD_EVERY = 20
PARTIAL_TEMPLATE_ENDPOINT = "/index.php/index/problem/gettkcode.html"
PARTIAL_SUBMIT_ENDPOINT = "/index.php/index/index/prob_submit_tk.html"
PARTIAL_PLACEHOLDER = "____qcodep____"
PENDING_STATUSES = {"waiting", "compiling", "running", "judging", "pending"}
PARTIAL_FORM_MARKERS = ("部分代码提交", "待填区", "填空", "detailtk")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clean_text(value: str) -> str:
    value = html.unescape(re.sub(r"<[^>]*>", " ", value))
    return re.sub(r"\s+", " ", value).strip()


class YoJProblemAccessDenied(ValueError):
    """The judge explicitly refused access to a single problem."""

    def __init__(self) -> None:
        super().__init__("PROBLEM_CONTEXT_ACCESS_DENIED")


class YoJClient:
    def __init__(self) -> None:
        self.opener = build_yoj_opener(HTTPCookieProcessor(CookieJar()))
        self.login_user = os.environ.get("YOJ_LOGIN_USER", "")
        self.login_pass = os.environ.get("YOJ_LOGIN_PASS", "")

    def request(
        self,
        path: str,
        data: dict[str, str] | None = None,
        referer: str = "",
        retry_safe: bool = False,
    ) -> str:
        url = urljoin(BASE + "/", path)
        validate_yoj_url(url)
        body = urlencode(data or {}).encode("utf-8") if data is not None else None
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) YOJ-verification-runner",
            "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
        }
        if referer:
            headers["Referer"] = urljoin(BASE + "/", referer)
        if data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            headers["X-Requested-With"] = "XMLHttpRequest"
        request = Request(url, data=body, headers=headers, method="POST" if data is not None else "GET")
        # Repeat safe reads within the same cookie session, not judge writes.
        # Even an accidental retry_safe=True must never duplicate a submission.
        safe_post = retry_safe and urlparse(url).path in {
            "/index.php/index/login/login2.html",
            "/index.php/index/problem/gettkcode.html",
            "/index.php/index/submissions/getcode.html",
        }
        attempts = 3 if data is None or safe_post else 1
        for attempt in range(1, attempts + 1):
            phase = "OPEN"
            try:
                with self.opener.open(request, timeout=35) as response:
                    phase = "READ"
                    return response.read().decode("utf-8", errors="replace")
            except OSError as exc:
                reason = classify_yoj_error(exc)
                if isinstance(exc, HTTPError):
                    with exc:
                        if (data is None and exc.code == 403 and exc.geturl() == url
                                and re.fullmatch(r"/index\.php/(?:index/)?problem/(?:detail|detailtk)/pno/\d+(?:/eno/\d+)?\.html", urlparse(url).path)):
                            try:
                                denial = exc.read(4096).decode("utf-8", errors="replace")
                            except OSError:
                                denial = ""
                            if (re.search(r"<title>\s*访问受限\s*</title>", denial, re.I)
                                    and re.search(r"<p>\s*无权查看或操作此题。\s*</p>", denial, re.I)):
                                raise YoJProblemAccessDenied() from None
                if reason != "YOJ_TRANSIENT_NETWORK_ERROR" or attempt >= attempts:
                    raise network_error(exc, url, attempt, phase) from None
                time.sleep(2 * attempt)

    def request_json(
        self,
        path: str,
        data: dict[str, str] | None = None,
        referer: str = "",
        retry_safe: bool = False,
    ) -> dict[str, Any]:
        raw = self.request(path, data, referer, retry_safe=retry_safe).lstrip("\ufeff")
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("JSON_RESPONSE_NOT_OBJECT")
        return payload

    def login(self) -> None:
        if not self.login_user or not self.login_pass:
            raise RuntimeError("YOJ_LOGIN_USER/YOJ_LOGIN_PASS 未设置；凭据只应由外部密钥存储注入")
        raw = self.request(
            "/index.php/index/login/login2.html",
            {"username": self.login_user, "passwd": self.login_pass},
            "/index.php/index/index/signin.html",
            retry_safe=True,
        ).lstrip("\ufeff")
        result = json.loads(raw)
        if str(result.get("status")) != "1":
            raise RuntimeError(f"YOJ 登录失败: {result}")


def candidate_info(path: Path) -> tuple[int, str] | None:
    match = re.match(r"^(\d{4})_提交_\d+_(.+)_可提交代码$", path.stem)
    if not match:
        return None
    return int(match.group(1)), match.group(2)


def ensure_report(path: Path, isolated: bool = False) -> None:
    """Create an empty evidence report for an explicitly isolated batch."""

    if path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    purpose = (
        "YOJ 在线哨兵复验证据；该文件属于被 .gitignore 排除的隔离批次，"
        "失败不得覆盖 canonical online-verification.json。"
        if isolated
        else "YOJ 在线复验证据；该文件属于被 .gitignore 排除的后台工作区，不替代原始归档。"
    )
    path.write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "purpose": purpose,
                "updatedAt": utc_now(),
                "site": BASE,
                "records": [],
                "skipped": [],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def load_context() -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]], dict[int, dict[str, Any]]]:
    data = json.loads((ROOT / "data" / "problems.json").read_text(encoding="utf-8"))
    problems = {int(row["problemNo"]): row for row in data.get("records", [])}
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    records = {int(row["problemNo"]): row for row in report.get("records", []) if row.get("problemNo") is not None}
    skips = {int(row["problemNo"]): row for row in report.get("skipped", []) if row.get("problemNo") is not None}
    return problems, records, skips


def save_report(records: dict[int, dict[str, Any]], skips: dict[int, dict[str, Any]]) -> None:
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    report["updatedAt"] = utc_now()
    report["records"] = [records[key] for key in sorted(records)]
    report["skipped"] = [skips[key] for key in sorted(skips)]
    temp_path = REPORT_PATH.with_name(REPORT_PATH.name + ".tmp")
    temp_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(REPORT_PATH)


def read_candidates() -> dict[int, tuple[Path, str]]:
    candidates: dict[int, tuple[Path, str]] = {}
    # Prefer the most reviewed candidate directory, but resolve each problem
    # through its manifest path first.  A broad directory scan can pick an
    # older submission of the same problem (for example 87), which then
    # falsely triggers CANDIDATE_SELECTION_STALE against the release gate.
    try:
        payload = json.loads((ROOT / "data" / "problems.json").read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        payload = {}
    for record in payload.get("records") or []:
        archive = record.get("archive") or {}
        direct_ref = str(archive.get("directlySubmittableCode") or "")
        if not direct_ref:
            continue
        raw_path = ROOT / direct_ref
        try:
            relative_path = raw_path.relative_to(ROOT / "代码库")
        except ValueError:
            continue
        problem_no = int(record["problemNo"]) if str(record.get("problemNo", "")).isdigit() else 0
        if problem_no <= 0:
            continue
        for directory_name in ("cleaned-code", "repaired-code", "cpp17-portable", "cpp17-compatible"):
            path = ROOT / "staging" / directory_name / relative_path
            if not path.is_file():
                continue
            info = candidate_info(path)
            if info is not None and info[0] == problem_no:
                candidates[problem_no] = (path, info[1])
                break

    # Keep the fallback for newly captured candidates whose generated problem
    # record has not yet been rebuilt into data/problems.json.
    for directory_name in ("cleaned-code", "repaired-code", "cpp17-portable", "cpp17-compatible"):
        directory = ROOT / "staging" / directory_name
        for path in sorted(directory.glob("????_*/*_可提交代码.*"), key=lambda item: item.as_posix()):
            info = candidate_info(path)
            if info is None or info[0] in candidates:
                continue
            candidates[info[0]] = (path, info[1])
    return candidates


def parse_form(page: str, problem_no: int, language: str) -> tuple[str, str | None]:
    if is_access_denied(page):
        raise ValueError("PROBLEM_CONTEXT_ACCESS_DENIED")
    form_tags = re.findall(r"<form\b[^>]*>", page, flags=re.I)
    submit_tag = next((tag for tag in form_tags if re.search(r"id=[\"']submit_code[\"']", tag, re.I)), "")
    if not submit_tag:
        page_text = clean_text(page).lower()
        if any(marker.lower() in page_text for marker in PARTIAL_FORM_MARKERS):
            raise ValueError("PARTIAL_CODE_FORM")
        raise ValueError("SUBMIT_FORM_NOT_FOUND")
    action_match = re.search(r"action=[\"']([^\"']+)[\"']", submit_tag, re.I)
    action = action_match.group(1) if action_match else "/index.php/index/index/prob_submit.html"
    pid_match = re.search(r"name=[\"']pid[\"'][^>]*value=[\"']([^\"']+)[\"']", page, re.I)
    if not pid_match:
        pid_match = re.search(r"value=[\"']([^\"']+)[\"'][^>]*name=[\"']pid[\"']", page, re.I)
    if not pid_match or int(pid_match.group(1)) != problem_no:
        raise ValueError("PROBLEM_ID_MISMATCH")
    if len(re.findall(r"id=[\"']editor[\"']", page, flags=re.I)) != 1:
        raise ValueError("SPECIAL_OR_MULTIPLE_EDITOR")
    if not re.search(r"name=[\"']code[\"']", page, flags=re.I):
        raise ValueError("CODE_FIELD_NOT_FOUND")
    values = set(re.findall(r"data-value=[\"']([^\"']+)[\"']", page, flags=re.I))
    if language not in values:
        raise ValueError(f"LANGUAGE_NOT_AVAILABLE:{language}")
    return urljoin(BASE + "/", action), pid_match.group(1)


def _non_whitespace_map(value: str) -> tuple[str, list[int]]:
    chars: list[str] = []
    positions: list[int] = []
    for index, char in enumerate(value):
        if not char.isspace():
            chars.append(char)
            positions.append(index)
    return "".join(chars), positions


def extract_partial_blocks(template: str, source: str) -> list[str]:
    """Extract the values for YOJ's ``____qcodep____`` blocks.

    YOJ renders the fixed framework asynchronously, so the ordinary HTML
    form parser cannot see a submit form.  Match the live framework against
    the cleaned full source while ignoring formatting-only whitespace.  A
    single-block source without ``main`` is also accepted as a deliberate
    fragment fallback; submission still requires independent local assembly.
    """

    parts = template.split(PARTIAL_PLACEHOLDER)
    block_count = len(parts) - 1
    if block_count <= 0:
        raise ValueError("PARTIAL_TEMPLATE_PLACEHOLDER_MISSING")

    normalized_source, source_positions = _non_whitespace_map(source)
    anchors: list[tuple[int, int] | None] = []
    cursor = 0
    for part in parts:
        normalized_part, _ = _non_whitespace_map(part)
        if not normalized_part:
            anchors.append(None)
            continue
        start = normalized_source.find(normalized_part, cursor)
        if start < 0:
            if block_count == 1 and source.strip() and not re.search(r"\bmain\s*\(", source):
                return [source.strip("\r\n")]
            raise ValueError("PARTIAL_TEMPLATE_SOURCE_MISMATCH")
        end = start + len(normalized_part)
        anchors.append((start, end))
        cursor = end

    def raw_end(index: int) -> int:
        anchor = anchors[index]
        if anchor is not None:
            return source_positions[anchor[1] - 1] + 1
        for previous in range(index - 1, -1, -1):
            if anchors[previous] is not None:
                return source_positions[anchors[previous][1] - 1] + 1
        return 0

    def raw_start(index: int) -> int:
        anchor = anchors[index]
        if anchor is not None:
            return source_positions[anchor[0]]
        for following in range(index + 1, len(anchors)):
            if anchors[following] is not None:
                return source_positions[anchors[following][0]]
        return len(source)

    return [source[raw_end(index) : raw_start(index + 1)].strip() for index in range(block_count)]


def partial_submission_payload(
    client: YoJClient,
    problem_no: int,
    source: str,
    language: str,
    referer: str,
    fallback_source: str = "",
) -> tuple[list[str], str, str]:
    payload = client.request_json(
        PARTIAL_TEMPLATE_ENDPOINT,
        {"pno": str(problem_no)},
        referer,
        retry_safe=True,
    )
    if str(payload.get("status")) != "1":
        raise ValueError(f"PARTIAL_TEMPLATE_UNAVAILABLE:{payload.get('info') or payload.get('status')}")
    template = str(payload.get("content") or "")
    try:
        blocks = extract_partial_blocks(template, source)
    except ValueError:
        if not fallback_source:
            raise
        blocks = extract_partial_blocks(template, fallback_source)
        normalized_source, _ = _non_whitespace_map(source)
        cursor = 0
        for block in blocks:
            normalized_block, _ = _non_whitespace_map(block)
            if not normalized_block:
                continue
            start = normalized_source.find(normalized_block, cursor)
            if start < 0:
                raise ValueError("PARTIAL_CANDIDATE_BLOCK_MISMATCH")
            cursor = start + len(normalized_block)
    compiler = language
    return blocks, compiler, template


def assemble_partial_template(template: str, blocks: list[str]) -> str:
    parts = template.split(PARTIAL_PLACEHOLDER)
    if len(parts) != len(blocks) + 1:
        raise ValueError("PARTIAL_TEMPLATE_BLOCK_COUNT_MISMATCH")
    result: list[str] = []
    for index, part in enumerate(parts[:-1]):
        result.extend((part, blocks[index]))
    result.append(parts[-1])
    return "".join(result)


def verify_assembled_payload(template: str, blocks: list[str], complete: Path, direct: Path) -> tuple[list[str], bytes]:
    """Bind the actual single-slot POST to the exact locally compiled program."""
    fragment = direct.read_bytes().decode('utf-8')
    if len(blocks) != 1 or blocks[0].strip('\r\n') != fragment.strip('\r\n'):
        raise ValueError('PARTIAL_ASSEMBLY_BLOCK_MISMATCH')
    program = assemble_partial_template(template, [fragment]).encode('utf-8')
    if program.replace(b'\r\n', b'\n') != complete.read_bytes().replace(b'\r\n', b'\n'):
        raise ValueError('PARTIAL_ASSEMBLY_LIVE_TEMPLATE_MISMATCH')
    return [fragment], program


def parse_submission_rows(page: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row_html in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, flags=re.I | re.S):
        sub_match = re.search(r"/submissions/detail/subno/(\d+)", row_html, re.I)
        pno_match = re.search(r"/problem/detail/pno/(\d+)", row_html, re.I)
        if not sub_match or not pno_match:
            continue
        status_match = re.search(r"class=[\"'][^\"']*\bstatus\b[^\"']*[\"'][^>]*>(.*?)</span>", row_html, re.I | re.S)
        score_match = re.search(r"class=[\"'][^\"']*\bscore\b[^\"']*[\"'][^>]*>(.*?)</span>", row_html, re.I | re.S)
        code_match = re.search(r"<a\b[^>]*>([^<]+)</a>\s*/\s*(\d+)\s*B", row_html, re.I | re.S)
        plain = clean_text(row_html)
        time_match = re.search(r"(\d+)\s*ms\b", plain)
        memory_match = re.search(r"(\d+)\s*KB\b", plain)
        rows.append(
            {
                "submissionNo": int(sub_match.group(1)),
                "problemNo": int(pno_match.group(1)),
                "status": clean_text(status_match.group(1)) if status_match else "UNKNOWN",
                "score": int(clean_text(score_match.group(1))) if score_match and clean_text(score_match.group(1)).isdigit() else 0,
                "timeMs": int(time_match.group(1)) if time_match else 0,
                "memoryKiB": int(memory_match.group(1)) if memory_match else 0,
                "language": clean_text(code_match.group(1)) if code_match else "",
                "submittedBytes": int(code_match.group(2)) if code_match else 0,
            }
        )
    return rows


def fetch_rows(client: YoJClient) -> list[dict[str, Any]]:
    return parse_submission_rows(client.request("/index.php/index/submissions/index.html"))


def recover_source(
    client: YoJClient,
    submission_no: int,
    candidate_bytes: bytes,
    alternate_expected: list[bytes] | None = None,
) -> dict[str, Any]:
    try:
        raw = client.request(
            "/index.php/index/submissions/getcode.html",
            {"subid": str(submission_no)},
            f"/index.php/index/submissions/detail/subno/{submission_no}.html",
        ).lstrip("\ufeff")
        payload = json.loads(raw)
        source = payload.get("code") if str(payload.get("status")) == "1" else None
        if not isinstance(source, str):
            raise ValueError("源码接口没有返回 code")
        source_bytes = source.encode("utf-8")
        alternate = alternate_expected or []
        candidate_exact = source_bytes == candidate_bytes
        alternate_exact = any(source_bytes == item for item in alternate)

        def canonicalize(value: bytes) -> bytes:
            normalized = value.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            return b"\n".join(line.rstrip() for line in normalized.split(b"\n")).rstrip(b"\n")

        canonical_source = canonicalize(source_bytes)
        candidate_canonical = canonical_source == canonicalize(candidate_bytes)
        alternate_canonical = any(canonical_source == canonicalize(item) for item in alternate)
        return {
            "status": "VISIBLE",
            "sourceVisibleInSubmissionDetail": True,
            "exactByteMatch": candidate_exact,
            "canonicalByteMatch": candidate_canonical,
            "templateExactByteMatch": alternate_exact,
            "templateCanonicalByteMatch": alternate_canonical,
            "sourceSha256": hashlib.sha256(source_bytes).hexdigest(),
            "canonicalSourceSha256": hashlib.sha256(canonical_source).hexdigest(),
            "matchNote": (
                "终端 getcode 接口回收源码并完成候选字节比对。"
                if candidate_exact
                else "终端回收源码与候选仅存在换行或行尾空白差异。"
                if candidate_canonical
                else "终端回收源码与在线固定框架拼接结果一致。"
                if alternate_exact
                else "终端回收源码与在线固定框架拼接结果仅存在换行或行尾空白差异。"
                if alternate_canonical
                else "终端 getcode 接口回收源码，但与本地候选内容不一致。"
            ),
        }
    except Exception as exc:  # noqa: BLE001 - evidence is retained as a review state
        return {
            "status": "PENDING_DETAIL",
            "sourceVisibleInSubmissionDetail": False,
            "exactByteMatch": False,
            "canonicalByteMatch": False,
            "matchNote": f"提交已完成，但 getcode 回收失败: {exc}",
        }


def make_record(
    problem: dict[str, Any],
    path: Path,
    language: str,
    row: dict[str, Any],
    client: YoJClient,
    alternate_expected: list[bytes] | None = None,
    submission_kind: str = "",
    partial_template_verified: bool = False,
) -> dict[str, Any]:
    candidate_bytes = path.read_bytes()
    submission_no = int(row["submissionNo"])
    round_trip = recover_source(client, submission_no, candidate_bytes, alternate_expected) if row["status"] == "Accepted" else {
        "status": "NOT_APPLICABLE",
        "sourceVisibleInSubmissionDetail": False,
        "exactByteMatch": False,
        "canonicalByteMatch": False,
        "matchNote": "提交结果不是 Accepted，暂不回收源码。",
    }
    record = {
        "problemNo": int(problem["problemNo"]),
        "title": str(problem.get("title") or path.parent.name.split("_", 1)[-1]),
        "language": language,
        "submissionNo": submission_no,
        "status": row["status"],
        "score": row["score"],
        "timeMs": row["timeMs"],
        "memoryKiB": row["memoryKiB"],
        "submittedBytes": row["submittedBytes"],
        "submissionDetailUrl": f"{BASE}/index.php/index/submissions/detail/subno/{submission_no}.html",
        "candidatePath": path.relative_to(ROOT).as_posix(),
        "candidateSha256": hashlib.sha256(candidate_bytes).hexdigest(),
        "roundTrip": round_trip,
        "verifiedAt": utc_now(),
    }
    if submission_kind:
        record["submissionKind"] = submission_kind
    if partial_template_verified:
        record["partialTemplateVerified"] = True
    return record


def record_skip(
    skips: dict[int, dict[str, Any]],
    problem: dict[str, Any],
    path: Path,
    language: str,
    reason: str,
    candidate_sha256: str,
) -> None:
    skips[int(problem["problemNo"])] = {
        "problemNo": int(problem["problemNo"]),
        "title": str(problem.get("title") or path.parent.name.split("_", 1)[-1]),
        "language": language,
        "candidatePath": path.relative_to(ROOT).as_posix(),
        "candidateSha256": candidate_sha256,
        "reason": reason,
        "recordedAt": utc_now(),
    }


def rebuild_public_index() -> None:
    # An isolated sentinel report is intentionally evidence-only.  Rebuilding
    # the canonical public index from it would allow a failed probe to affect
    # PUBLIC_READY or the tracked README, so only the normal report may trigger
    # this compatibility refresh.
    if REPORT_PATH.resolve() != CANONICAL_REPORT_PATH.resolve():
        return
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "build_initial.py"), '--preserve-frozen', '--no-download-assets'],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )
    if result.returncode:
        print(f"  README 构建失败，保留在线记录: {result.stderr[-500:]}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="可恢复、限速的 YOJ 在线复验执行器")
    parser.add_argument(
        "--max-submissions",
        type=int,
        default=int(os.environ.get("YOJ_MAX_SUBMISSIONS", "50")),
        help="本轮最多发出的新提交数，默认 50；仍受候选、门禁和站点终态限制",
    )
    parser.add_argument(
        "--submit-interval",
        type=float,
        default=float(os.environ.get("YOJ_SUBMIT_INTERVAL", str(SUBMIT_INTERVAL))),
        help="相邻提交的最小间隔秒数，默认 15",
    )
    parser.add_argument(
        "--reverify-accepted",
        action="store_true",
        help="即使候选哈希未变化也重新验证；定时任务默认不启用",
    )
    parser.add_argument(
        "--retry-abnormal",
        action="store_true",
        help="重试同一候选的非 Accepted 提交和已跳过题目；仅用于明确的调试批次",
    )
    parser.add_argument(
        "--problem",
        dest="problem_nos",
        action="append",
        type=int,
        help="只处理指定题号，可重复传入；用于隔离在线调试批次",
    )
    parser.add_argument(
        "--cpp17-problem",
        dest="cpp17_problems",
        action="append",
        type=int,
        help="对指定题目使用题面实际提供的 cpp17 语言值提交",
    )
    parser.add_argument(
        "--report",
        type=Path,
        help=(
            "将证据写入指定的 staging 报告；用于隔离哨兵批次。"
            "默认使用 canonical online-verification.json"
        ),
    )
    args = parser.parse_args()
    if args.max_submissions < 0 or args.submit_interval < 0:
        raise SystemExit("--max-submissions 和 --submit-interval 不能为负数")
    global REPORT_PATH
    if args.report:
        REPORT_PATH = args.report if args.report.is_absolute() else (ROOT / args.report)
        REPORT_PATH = REPORT_PATH.resolve()
    ensure_report(REPORT_PATH, isolated=REPORT_PATH.resolve() != CANONICAL_REPORT_PATH.resolve())
    problems, records, skips = load_context()
    candidates = read_candidates()
    selected_problems = set(args.problem_nos or [])
    cpp17_problems = set(args.cpp17_problems or [])
    client = YoJClient()
    client.login()
    print(f"登录成功；候选题目 {len(candidates)} 道，已有提交证据 {len(records)} 道，已跳过 {len(skips)} 道。", flush=True)
    last_submit_at = 0.0
    completed_since_build = 0
    actual_submissions = 0

    for problem_no in sorted(candidates):
        if selected_problems and problem_no not in selected_problems:
            continue
        if actual_submissions >= args.max_submissions:
            print(f"达到本轮提交预算 {args.max_submissions}，保存检查点后停止。", flush=True)
            break
        path, language = candidates[problem_no]
        submit_language = "cpp17" if problem_no in cpp17_problems else language
        candidate_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        previous = records.get(problem_no)
        problem = problems.get(problem_no, {"problemNo": problem_no, "title": path.parent.name.split("_", 1)[-1]})
        complete_candidate, direct_candidate = candidate_paths(problem)
        assembled = bool(complete_candidate is not None and is_assembled_candidate(problem, complete_candidate, ROOT))
        assembled_sha = hashlib.sha256(complete_candidate.read_bytes()).hexdigest() if assembled else ''
        assembly_needs_verification = assembled and (
            (previous or {}).get('assembledProgramSha256') != assembled_sha
            or (previous or {}).get('partialTemplateVerified') is not True
            or (previous or {}).get('submissionKind') != 'PARTIAL_CODE'
        )
        if (
            previous
            and previous.get("manualBrowserEvidence")
            and previous.get("status") == "Accepted"
            and not args.reverify_accepted
            and not assembly_needs_verification
        ):
            # Browser-confirmed evidence may intentionally point at a
            # submitted source that is not yet recoverable as a repository
            # candidate.  Do not erase it merely because the automated
            # candidate directory selects a different file on the next run.
            continue
        if previous and previous.get("candidateSha256") == candidate_sha256:
            if previous.get("status") == "Accepted":
                if previous.get("localFragmentOverride") and not assembled:
                    # A live partial-code submission has already established
                    # the online result.  Its standalone-fragment local gate
                    # intentionally prevents PUBLIC_READY, so a nightly
                    # backlog pass must not create duplicate submissions.
                    continue
                if not args.reverify_accepted and not assembly_needs_verification:
                    continue
            elif not args.retry_abnormal:
                continue
        previous_skip = skips.get(problem_no)
        if previous_skip and previous_skip.get("candidateSha256") == candidate_sha256:
            if previous_skip.get("reason") == "SUBMISSION_STATE_UNCERTAIN":
                print(f"[{problem_no}] 上次提交状态不明；保留断点，需核对远端记录后解除，禁止自动重发。", flush=True)
                return 3
            if not args.retry_abnormal:
                continue
        # A changed candidate is a new submission intent.  Remove only the
        # old per-problem pointer; the immutable YOJ submission evidence stays
        # in the previous Git/staging snapshot if an operator needs it.
        records.pop(problem_no, None)
        skips.pop(problem_no, None)
        gate_reasons = local_gate_reasons(problem_no, complete_candidate, direct_candidate)
        if direct_candidate is None or direct_candidate.resolve() != path.resolve():
            gate_reasons.append("CANDIDATE_SELECTION_STALE")
        if requires_template_assembly(problem, ROOT) and not assembled:
            gate_reasons.append('TEMPLATE_ASSEMBLY_EVIDENCE_MISSING')
        if gate_reasons:
            reason = "LOCAL_GATE_" + "+".join(sorted(set(gate_reasons)))
            record_skip(skips, problem, path, submit_language, reason, candidate_sha256)
            save_report(records, skips)
            print(f"[{problem_no}] 跳过：{reason}", flush=True)
            continue

        partial_codes: list[str] | None = None
        partial_compiler = submit_language
        partial_expected: list[bytes] = []
        submit_kind = "STANDARD_CODE"
        partial_template_verified = False
        try:
            detail_path = contextual_problem_path(problem_no, problem.get("problemUrl"))
            partial_path = contextual_problem_path(problem_no, problem.get("problemUrl"), partial=True)
            page = client.request(detail_path)
            try:
                action, pid = parse_form(page, problem_no, submit_language)
                if assembled:
                    raise ValueError('PARTIAL_ASSEMBLY_FORM_CHANGED')
                submit_kind = "STANDARD_CODE"
            except ValueError as exc:
                if str(exc) != 'PARTIAL_CODE_FORM' and not (
                    str(exc) == 'SUBMIT_FORM_NOT_FOUND' and any(marker in page for marker in PARTIAL_FORM_MARKERS)
                ):
                    raise
                if not assembled:
                    raise ValueError('TEMPLATE_ASSEMBLY_EVIDENCE_MISSING')
                archive = problem.get("archive") or {}
                raw_complete_ref = str(archive.get("completeCode") or "")
                raw_complete_path = ROOT / raw_complete_ref if raw_complete_ref else None
                fallback_source = ""
                if raw_complete_path is not None and raw_complete_path.is_file() and raw_complete_path != path:
                    fallback_source = raw_complete_path.read_text(encoding="utf-8")
                partial_codes, partial_compiler, template = partial_submission_payload(
                    client,
                    problem_no,
                    path.read_text(encoding="utf-8"),
                    submit_language,
                    partial_path,
                    fallback_source,
                )
                action, pid, submit_kind = PARTIAL_SUBMIT_ENDPOINT, str(problem_no), "PARTIAL_CODE"
                partial_template_verified = True
                if assembled:
                    partial_codes, _ = verify_assembled_payload(template, partial_codes, complete_candidate, path)
                if partial_codes:
                    partial_expected.append(assemble_partial_template(template, partial_codes).encode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - persist the exact gate failure
            reason = str(exc)
            record_skip(skips, problem, path, submit_language, reason, candidate_sha256)
            save_report(records, skips)
            print(f"[{problem_no}] 跳过：{reason}", flush=True)
            if isinstance(exc, (YoJNetworkError, URLError, ConnectionError, TimeoutError)):
                print("网络/访问异常；停止本批，等待调度器下一窗口重试。", flush=True)
                return 3
            continue

        wait_for = args.submit_interval - (time.monotonic() - last_submit_at)
        if wait_for > 0:
            print(f"[{problem_no}] 等待提交间隔 {wait_for:.1f}s", flush=True)
            time.sleep(wait_for)

        try:
            baseline_rows = fetch_rows(client)
            baseline_max = max((int(row["submissionNo"]) for row in baseline_rows), default=0)
            # Persist intent before the non-idempotent POST. A lost response
            # must not result in an automatic duplicate on the next run.
            record_skip(skips, problem, path, submit_language, "SUBMISSION_STATE_UNCERTAIN", candidate_sha256)
            skips[problem_no]["baselineSubmissionNo"] = baseline_max
            save_report(records, skips)
            if submit_kind == "PARTIAL_CODE":
                response = client.request_json(
                    action,
                    {
                        "pno": str(problem_no),
                        "codes": json.dumps(partial_codes or [], ensure_ascii=False),
                        "compiler": partial_compiler,
                    },
                    partial_path,
                )
            else:
                raw_response = client.request(
                    action,
                    {"language": submit_language, "code": path.read_text(encoding="utf-8"), "pid": str(pid)},
                    detail_path,
                )
                try:
                    response = json.loads(raw_response.lstrip("\ufeff"))
                except (TypeError, ValueError, json.JSONDecodeError):
                    response = {}
            if isinstance(response, dict) and str(response.get("status")) not in {"", "1", "None"}:
                raise RuntimeError(f"SUBMISSION_REJECTED:{response.get('info') or response.get('status')}")
            last_submit_at = time.monotonic()
            row: dict[str, Any] | None = None
            for _ in range(POLL_LIMIT):
                rows = fetch_rows(client)
                fresh = [item for item in rows if item["submissionNo"] > baseline_max and item["problemNo"] == problem_no]
                if fresh:
                    row = fresh[0]
                    if row["status"].lower() not in PENDING_STATUSES:
                        break
                time.sleep(POLL_INTERVAL)
            if row is None:
                raise RuntimeError("SUBMISSION_STATUS_UNKNOWN")
            if row["status"].lower() in PENDING_STATUSES:
                raise RuntimeError(f"SUBMISSION_STATUS_UNKNOWN:{row['submissionNo']}:{row['status']}")
            records[problem_no] = make_record(
                problem,
                path,
                submit_language,
                row,
                client,
                partial_expected,
                submit_kind,
                partial_template_verified,
            )
            if assembled:
                records[problem_no]['assembledProgramSha256'] = assembled_sha
            skips.pop(problem_no, None)
            save_report(records, skips)
            actual_submissions += 1
            completed_since_build += 1
            print(
                f"[{problem_no}] {problem.get('title', '')} -> {row['status']} "
                f"#{row['submissionNo']} ({row['timeMs']} ms, {row['memoryKiB']} KB)",
                flush=True,
            )
            if completed_since_build >= BUILD_EVERY:
                rebuild_public_index()
                completed_since_build = 0
        except Exception as exc:  # noqa: BLE001 - unknown submission state must stop
            save_report(records, skips)
            print(f"[{problem_no}] 停止：{exc}。已保存此前进度，不自动重发。", flush=True)
            return 3

    if completed_since_build:
        rebuild_public_index()
    print(f"批处理完成：本次新增提交 {actual_submissions} 道；提交证据总数 {len(records)}；跳过 {len(skips)} 道。", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
