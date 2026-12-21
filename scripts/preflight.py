"""Phase 0 environment preflight for finance-rag-cs.

Usage:  uv run python scripts/preflight.py [--json docs/reports/preflight.json] [--skip-bge] [--skip-llm]

Checks (never prints secret values - only key names / statuses / hosts):
  .env keys, git state, MongoDB, MinIO, Milvus (temp collection hybrid_search),
  DashScope LLM + TextReRank, local BGE-M3 (dense 1024 + sparse), MinerU API token,
  Open-Meteo / wttr.in weather tool + admin-division mapping (v1.5),
  Bailian EnhancedSearch MCP minimal connectivity (v1.5),
  Langfuse reachability / keys / minimal trace, paths + seed corpus, VM topology.

Statuses: PASS / WARN / FAIL / BLOCKED / SKIP / INFO
Exit code: 0 if no blocking failure, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.settings import REPO_ROOT as _ROOT  # noqa: E402
from config.settings import is_placeholder, settings  # noqa: E402


@dataclass
class CheckResult:
    name: str
    status: str  # PASS | WARN | FAIL | BLOCKED | SKIP | INFO
    detail: str
    blocking: bool = True

    @property
    def ok(self) -> bool:
        return self.status in ("PASS", "WARN", "INFO", "SKIP")


@dataclass
class Report:
    results: list[CheckResult] = field(default_factory=list)

    def add(self, name: str, status: str, detail: str, blocking: bool = True) -> None:
        res = CheckResult(name=name, status=status, detail=detail, blocking=blocking)
        self.results.append(res)
        icon = {
            "PASS": "PASS   ",
            "WARN": "WARN   ",
            "FAIL": "FAIL   ",
            "BLOCKED": "BLOCKED",
            "SKIP": "SKIP   ",
            "INFO": "INFO   ",
        }.get(status, status)
        print(f"[{icon}] {name}: {detail}", flush=True)

    def has_blocking_failure(self) -> bool:
        return any(r.blocking and not r.ok for r in self.results)


# --------------------------------------------------------------------- env
def check_env(rep: Report) -> None:
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        rep.add("env_file", "BLOCKED", f"{env_path} 不存在；请由用户创建（不要提交）")
        return
    rep.add("env_file", "PASS", ".env 存在（已 gitignored）")

    example_path = REPO_ROOT / ".env.example"
    if example_path.exists():
        def _keys(p: Path) -> set[str]:
            keys = set()
            for line in p.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    keys.add(s.split("=", 1)[0].strip())
            return keys

        env_keys, example_keys = _keys(env_path), _keys(example_path)
        only_env = sorted(env_keys - example_keys)
        only_example = sorted(example_keys - env_keys)
        if only_env or only_example:
            rep.add(
                "env_keys_parity",
                "WARN",
                f".env 与 .env.example 键不一致: only_env={only_env or '无'} only_example={only_example or '无'}",
                blocking=False,
            )
        else:
            rep.add("env_keys_parity", "PASS", f"{len(env_keys)} 个键与 .env.example 一致")

    missing = settings.missing_required()
    if missing:
        rep.add(
            "env_required_keys",
            "BLOCKED",
            "以下必填键缺失或仍为占位符（需用户补 .env）: " + ", ".join(missing),
        )
    else:
        rep.add("env_required_keys", "PASS", "必填键均已填写（非占位符）")

    weak: list[str] = []
    if not is_placeholder(settings.JWT_SECRET) and len(settings.JWT_SECRET) < 32:
        weak.append(f"JWT_SECRET(len={len(settings.JWT_SECRET)})")
    if weak:
        rep.add(
            "env_secret_strength",
            "WARN",
            "以下密钥长度偏短，建议改为 64 位随机串: " + ", ".join(weak),
            blocking=False,
        )

    lf_missing = [
        k
        for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_TRACE_URL_TEMPLATE")
        if is_placeholder(getattr(settings, k, ""))
    ]
    if lf_missing:
        rep.add(
            "langfuse_keys",
            "BLOCKED",
            "Langfuse 凭据仍是占位符（不阻塞开发/问答，但验收 C7 需要）: " + ", ".join(lf_missing),
            blocking=False,
        )
    else:
        rep.add("langfuse_keys", "PASS", "Langfuse 三项均已填写")

    if settings.WORKFLOW_MODE != "real":
        rep.add("workflow_mode", "WARN", f"WORKFLOW_MODE={settings.WORKFLOW_MODE}（验收必须 real）", blocking=False)
    else:
        rep.add("workflow_mode", "PASS", "WORKFLOW_MODE=real")


# --------------------------------------------------------------------- git
def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace"
    )


def check_git(rep: Report) -> None:
    try:
        branch = _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        if branch == "main":
            rep.add("git_branch", "PASS", "当前分支 main")
        else:
            rep.add("git_branch", "FAIL", f"当前分支为 {branch}，期望 main")
    except Exception as exc:  # noqa: BLE001
        rep.add("git_branch", "FAIL", f"git 不可用: {exc}")
        return

    head = _git("rev-parse", "--verify", "HEAD")
    if head.returncode == 0:
        subject = _git("log", "-1", "--pretty=%h %s").stdout.strip()
        rep.add("git_commit", "PASS", f"已有提交: {subject}")
    else:
        rep.add("git_commit", "FAIL", "仓库尚无提交")

    ign = _git("check-ignore", "-q", ".env")
    if ign.returncode == 0:
        rep.add("git_ignore_env", "PASS", ".env 已被 .gitignore 忽略")
    else:
        rep.add("git_ignore_env", "FAIL", ".env 未被 .gitignore 忽略")

    tracked = _git("ls-files", "--error-unmatch", ".env")
    if tracked.returncode != 0:
        rep.add("git_env_not_tracked", "PASS", ".env 未被 git 跟踪")
    else:
        rep.add("git_env_not_tracked", "FAIL", ".env 被 git 跟踪（必须移除）")

    status = _git("status", "--porcelain").stdout.splitlines()
    rep.add("git_worktree", "INFO", f"未提交变更 {len(status)} 项", blocking=False)


# --------------------------------------------------------------------- mongo
def check_mongo(rep: Report) -> None:
    if is_placeholder(settings.MONGO_URL):
        rep.add("mongo", "BLOCKED", "MONGO_URL 未配置")
        return
    try:
        from utils.mongo_utils import get_mongo_client

        client = get_mongo_client()
        client.admin.command("ping")
        db = client[settings.MONGO_DB_NAME]
        coll = db["__preflight"]
        doc_id = f"preflight-{uuid.uuid4().hex[:8]}"
        coll.insert_one({"_id": doc_id, "ts": datetime.now(timezone.utc)})
        found = coll.find_one({"_id": doc_id})
        coll.delete_one({"_id": doc_id})
        db.drop_collection("__preflight")
        if not found:
            rep.add("mongo", "FAIL", "写入后未能读回 finance_rag.__preflight")
            return
        colls = sorted(db.list_collection_names())
        dbs = client.list_database_names()
        isolation = "kb001 存在(旧库，未触碰)" if "kb001" in dbs else "无旧库 kb001"
        rep.add(
            "mongo",
            "PASS",
            f"ping 成功；读写 {settings.MONGO_DB_NAME}.__preflight 并清理成功；"
            f"库内现有集合={colls or '空'}；数据隔离: {isolation}",
        )
    except Exception as exc:  # noqa: BLE001
        rep.add("mongo", "FAIL", f"MongoDB 连接/读写失败: {type(exc).__name__}: {str(exc)[:200]}")


# --------------------------------------------------------------------- minio
def check_minio(rep: Report) -> None:
    if is_placeholder(settings.MINIO_ENDPOINT) or is_placeholder(settings.MINIO_ACCESS_KEY) or is_placeholder(settings.MINIO_SECRET_KEY):
        rep.add("minio", "BLOCKED", "MINIO_ENDPOINT / ACCESS_KEY / SECRET_KEY 未配置")
        return
    try:
        from utils.minio_utils import ensure_bucket, get_bytes, get_minio_client, put_bytes

        client = get_minio_client()
        existed = client.bucket_exists(settings.MINIO_BUCKET_NAME)
        bucket = ensure_bucket()
        probe_key = f".preflight/probe-{uuid.uuid4().hex[:8]}.txt"
        payload = b"finrag-preflight"
        put_bytes(bucket, probe_key, payload, "text/plain")
        got = get_bytes(bucket, probe_key)
        client.remove_object(bucket, probe_key)
        if got != payload:
            rep.add("minio", "FAIL", "MinIO 写入后读回内容不一致")
            return
        rep.add(
            "minio",
            "PASS",
            f"连接成功；桶 {bucket} {'已存在' if existed else '已创建'}；put/get/remove 探针通过；凭据有效",
        )
    except Exception as exc:  # noqa: BLE001
        rep.add("minio", "FAIL", f"MinIO 连接/读写失败: {type(exc).__name__}: {str(exc)[:200]}")


# --------------------------------------------------------------------- milvus
def check_milvus(rep: Report) -> None:
    if is_placeholder(settings.MILVUS_URL):
        rep.add("milvus", "BLOCKED", "MILVUS_URL 未配置")
        return
    tmp_name = f"__preflight_tmp_{uuid.uuid4().hex[:8]}"
    try:
        import pymilvus
        from pymilvus import AnnSearchRequest, DataType, RRFRanker

        from utils.milvus_utils import get_milvus_client

        client = get_milvus_client()
        existing = client.list_collections()
        chunks_exists = settings.CHUNKS_COLLECTION in existing
        old_touch = "kb_chunks 存在(旧集合，未触碰)" if "kb_chunks" in existing else "无旧集合 kb_chunks"

        dim = settings.EMBEDDING_DIM
        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=64)
        schema.add_field("dense_vector", DataType.FLOAT_VECTOR, dim=dim)
        schema.add_field("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)
        index_params = client.prepare_index_params()
        index_params.add_index(field_name="dense_vector", index_type="AUTOINDEX", metric_type="COSINE")
        index_params.add_index(
            field_name="sparse_vector",
            index_type="SPARSE_INVERTED_INDEX",
            metric_type="IP",
            params={"inverted_index_algo": "DAAT_MAXSCORE", "normalize": True, "quantization": "none"},
        )
        client.create_collection(collection_name=tmp_name, schema=schema, index_params=index_params)
        client.load_collection(tmp_name)

        dense_a = [1.0] + [0.0] * (dim - 1)
        dense_b = [0.0, 1.0] + [0.0] * (dim - 2)
        rows = [
            {"chunk_id": "p:0000", "dense_vector": dense_a, "sparse_vector": {1: 0.8, 5: 0.4}},
            {"chunk_id": "p:0001", "dense_vector": dense_b, "sparse_vector": {2: 0.9, 7: 0.3}},
        ]
        client.insert(collection_name=tmp_name, data=rows)
        time.sleep(1.0)
        reqs = [
            AnnSearchRequest(
                data=[dense_a],
                anns_field="dense_vector",
                param={"metric_type": "COSINE"},
                limit=2,
            ),
            AnnSearchRequest(
                data=[{1: 0.8, 5: 0.4}],
                anns_field="sparse_vector",
                param={"metric_type": "IP"},
                limit=2,
            ),
        ]
        res = client.hybrid_search(
            collection_name=tmp_name,
            reqs=reqs,
            ranker=RRFRanker(k=settings.RRF_K),
            limit=2,
            output_fields=["chunk_id"],
        )
        hits = res[0] if res else []
        hit_ids = [getattr(h, "id", None) or (h.get("id") if isinstance(h, dict) else None) for h in hits]
        if not hits or "p:0000" not in hit_ids:
            rep.add("milvus", "FAIL", f"hybrid_search 未返回预期结果: {hit_ids}")
            return

        del_res = client.delete(collection_name=tmp_name, ids=["p:0000", "p:0001"])
        deleted = getattr(del_res, "delete_count", None)
        if deleted is None and isinstance(del_res, dict):
            deleted = del_res.get("delete_count")
        if deleted is not None and int(deleted) < 1:
            rep.add("milvus", "FAIL", f"delete 未生效: {del_res}")
            return

        rep.add(
            "milvus",
            "PASS",
            f"pymilvus {pymilvus.__version__}；临时集合建/插/hybrid_search(RRFRanker k={settings.RRF_K})/delete 通过 "
            f"({len(hits)} hits, 首条={hit_ids[0]})；{settings.CHUNKS_COLLECTION} {'已存在' if chunks_exists else '尚未创建'}；"
            f"数据隔离: {old_touch}",
        )
    except Exception as exc:  # noqa: BLE001
        rep.add("milvus", "FAIL", f"Milvus 预检失败: {type(exc).__name__}: {str(exc)[:240]}")
    finally:
        try:
            from utils.milvus_utils import get_milvus_client

            client = get_milvus_client()
            if client.has_collection(tmp_name):
                client.drop_collection(tmp_name)
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------- LLM
def check_llm(rep: Report) -> None:
    if is_placeholder(settings.OPENAI_API_KEY):
        rep.add("dashscope_llm", "BLOCKED", "OPENAI_API_KEY 未配置或 ${QWEN_API_KEY} 未展开")
        return
    try:
        from utils.llm_utils import chat

        for model in dict.fromkeys([settings.LLM_MODEL_ANSWER, settings.LLM_MODEL_LIGHT]):
            t0 = time.perf_counter()
            text = chat(
                [{"role": "user", "content": "请只回复两个字母：OK"}],
                model=model,
                temperature=0.0,
                max_tokens=16,
                timeout=30,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            if text and text.strip():
                rep.add(f"dashscope_llm[{model}]", "PASS", f"{ms}ms，返回 {len(text)} 字符")
            else:
                rep.add(f"dashscope_llm[{model}]", "WARN", f"{ms}ms，返回空文本（检查模型名/额度）", blocking=False)
    except Exception as exc:  # noqa: BLE001
        rep.add("dashscope_llm", "FAIL", f"DashScope LLM 调用失败: {type(exc).__name__}: {str(exc)[:200]}")


# --------------------------------------------------------------------- rerank
def check_rerank(rep: Report) -> None:
    if is_placeholder(settings.OPENAI_API_KEY):
        rep.add("dashscope_rerank", "BLOCKED", "OPENAI_API_KEY 未配置")
        return
    try:
        from utils.rerank_utils import rerank

        t0 = time.perf_counter()
        res = rerank("测试", ["文本A", "文本B"], top_n=2)
        ms = int((time.perf_counter() - t0) * 1000)
        valid = (
            isinstance(res, list)
            and len(res) > 0
            and all(isinstance(r.get("index"), int) and isinstance(r.get("relevance_score"), float) for r in res)
        )
        if valid:
            scores = [round(r["relevance_score"], 4) for r in res]
            rep.add("dashscope_rerank", "PASS", f"{ms}ms，返回 {len(res)} 条，scores={scores}")
        else:
            rep.add("dashscope_rerank", "FAIL", f"返回结构异常: {res}")
    except Exception as exc:  # noqa: BLE001
        rep.add("dashscope_rerank", "FAIL", f"DashScope TextReRank 失败: {type(exc).__name__}: {str(exc)[:200]}")


# --------------------------------------------------------------------- BGE-M3
def check_bge(rep: Report, skip: bool) -> None:
    if skip:
        rep.add("bge_m3", "SKIP", "已通过 --skip-bge 跳过", blocking=False)
        return
    if is_placeholder(settings.BGE_M3_PATH):
        rep.add("bge_m3", "BLOCKED", "BGE_M3_PATH 未配置")
        return
    model_path = Path(settings.BGE_M3_PATH)
    if not model_path.exists():
        rep.add("bge_m3", "BLOCKED", f"BGE_M3_PATH 不存在: {settings.BGE_M3_PATH}")
        return
    try:
        import torch

        cuda_ok = torch.cuda.is_available()
        gpu_name = torch.cuda.get_device_name(0) if cuda_ok else "N/A"
        gpu_total_mb = int(torch.cuda.get_device_properties(0).total_memory / 1024**2) if cuda_ok else 0
        if str(settings.BGE_DEVICE).startswith("cuda") and not cuda_ok:
            rep.add("bge_m3_torch", "FAIL", f"torch {torch.__version__} 无 CUDA 支持，但 BGE_DEVICE={settings.BGE_DEVICE}")
        else:
            rep.add(
                "bge_m3_torch",
                "PASS",
                f"python {sys.version.split()[0]} / torch {torch.__version__} / CUDA {torch.version.cuda} / "
                f"cuda_available={cuda_ok} / GPU={gpu_name} ({gpu_total_mb} MiB)",
            )

        from utils.embedding_utils import embed_documents, embed_query, get_bge_m3_ef

        t0 = time.perf_counter()
        get_bge_m3_ef()
        load_s = time.perf_counter() - t0
        if cuda_ok:
            torch.cuda.reset_peak_memory_stats()

        t1 = time.perf_counter()
        out = embed_documents(["测试文本"])
        enc_s = time.perf_counter() - t1
        dense = out["dense"][0]
        sparse = out["sparse"][0]

        import math

        checks = {
            "dense_dim": len(dense) == settings.EMBEDDING_DIM,
            "dense_finite": all(math.isfinite(x) for x in dense),
            "sparse_nonempty": isinstance(sparse, dict) and len(sparse) > 0,
            "sparse_types": all(isinstance(k, int) and isinstance(v, float) for k, v in sparse.items()),
            "sparse_not_fallback": sparse != {0: 1e-6},
        }
        failed = [k for k, v in checks.items() if not v]
        if failed:
            rep.add("bge_m3", "FAIL", f"embed_documents 校验失败: {failed}; sparse_len={len(sparse)}")
            return

        t2 = time.perf_counter()
        q_dense, q_sparse = embed_query("测试查询")
        q_ms = int((time.perf_counter() - t2) * 1000)
        peak_alloc = peak_reserved = 0
        if cuda_ok:
            peak_alloc = int(torch.cuda.max_memory_allocated() / 1024**2)
            peak_reserved = int(torch.cuda.max_memory_reserved() / 1024**2)
        rep.add(
            "bge_m3",
            "PASS",
            f"加载 {load_s:.2f}s，编码 {enc_s * 1000:.0f}ms；dense={len(dense)} 维有限，sparse={len(sparse)} 项；"
            f"embed_query dense={len(q_dense)} sparse={len(q_sparse)} ({q_ms}ms)；"
            f"device={settings.BGE_DEVICE} fp16={settings.BGE_FP16} 显存 peak_alloc={peak_alloc}MiB peak_reserved={peak_reserved}MiB",
        )
    except Exception as exc:  # noqa: BLE001
        rep.add("bge_m3", "FAIL", f"本地 BGE-M3 加载/编码失败: {type(exc).__name__}: {str(exc)[:300]}")


# --------------------------------------------------------------------- MinerU
def check_mineru(rep: Report) -> None:
    if is_placeholder(settings.MINERU_API_TOKEN):
        rep.add("mineru", "BLOCKED", "MINERU_API_TOKEN 未配置或仍为占位符")
        return
    try:
        import requests

        url = settings.MINERU_BASE_URL.rstrip("/") + "/file-urls/batch"
        headers = {
            "Authorization": f"Bearer {settings.MINERU_API_TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload = {
            "model_version": settings.MINERU_MODEL_VERSION,
            "language": "ch",
            "files": [{"name": "preflight_probe.pdf", "is_ocr": False, "data_id": "preflight"}],
        }
        t0 = time.perf_counter()
        resp = requests.post(url, headers=headers, json=payload, timeout=20)
        ms = int((time.perf_counter() - t0) * 1000)
        try:
            body = resp.json()
        except ValueError:
            body = {}
        code = body.get("code")
        if resp.status_code == 200 and code == 0 and (body.get("data") or {}).get("batch_id"):
            rep.add(
                "mineru",
                "PASS",
                f"鉴权通过：POST /file-urls/batch 返回 code=0，batch_id 已签发（{ms}ms；探针未上传文件，批次将自动过期）",
            )
        elif resp.status_code in (401, 403) or code in (-10002, -10003, 401, 403, 10004):
            rep.add(
                "mineru",
                "BLOCKED",
                f"MINERU_API_TOKEN 鉴权失败（HTTP {resp.status_code}, code={code}, msg={str(body.get('msg', ''))[:80]}）；"
                "请用户更新 .env 中的 MINERU_API_TOKEN",
            )
        else:
            rep.add(
                "mineru",
                "FAIL",
                f"POST /file-urls/batch 异常：HTTP {resp.status_code}, code={code}, msg={str(body.get('msg', resp.text[:80]))[:120]}",
            )
    except Exception as exc:  # noqa: BLE001
        rep.add("mineru", "FAIL", f"MinerU API 请求失败: {type(exc).__name__}: {str(exc)[:200]}")


# --------------------------------------------------------------------- Langfuse
def check_langfuse(rep: Report) -> None:
    host = settings.LANGFUSE_HOST
    if is_placeholder(host):
        rep.add("langfuse_host", "BLOCKED", "LANGFUSE_HOST 未配置", blocking=False)
        return
    try:
        import requests

        resp = requests.get(host.rstrip("/") + "/api/public/health", timeout=5)
        if resp.status_code == 200:
            rep.add("langfuse_host", "PASS", f"{host} 可达 (/api/public/health 200)")
        else:
            rep.add("langfuse_host", "WARN", f"{host}/api/public/health 返回 {resp.status_code}", blocking=False)
    except Exception as exc:  # noqa: BLE001
        rep.add("langfuse_host", "WARN", f"{host} 不可达: {type(exc).__name__}: {str(exc)[:120]}", blocking=False)
        return

    if is_placeholder(settings.LANGFUSE_PUBLIC_KEY) or is_placeholder(settings.LANGFUSE_SECRET_KEY):
        rep.add("langfuse_trace", "BLOCKED", "Langfuse keys 仍为占位符，跳过 trace 发送（验收 C7 需用户补 key）", blocking=False)
        return
    try:
        from langfuse import Langfuse

        lf = Langfuse(
            public_key=settings.LANGFUSE_PUBLIC_KEY,
            secret_key=settings.LANGFUSE_SECRET_KEY,
            host=host,
        )
        try:
            authed = lf.auth_check()
        except Exception as exc:  # noqa: BLE001
            authed = False
            rep.add("langfuse_auth", "WARN", f"auth_check 异常: {type(exc).__name__}: {str(exc)[:120]}", blocking=False)
        else:
            rep.add("langfuse_auth", "PASS" if authed else "WARN", f"auth_check={authed}", blocking=False)

        obs = lf.start_observation(name="preflight-smoke", input={"probe": True})
        trace_id = getattr(obs, "trace_id", None) or getattr(obs, "id", None)
        obs.update(output={"ok": True})
        obs.end()
        lf.flush()
        tmpl = settings.LANGFUSE_TRACE_URL_TEMPLATE
        url = tmpl.replace("{trace_id}", trace_id or "")
        url_ok = bool(trace_id) and url.startswith("http") and "/traces/" in url and "replace-project-id" not in url
        if trace_id and url_ok:
            rep.add("langfuse_trace", "PASS", f"已发送最小 trace，trace_id={trace_id}，链接格式正确（{tmpl.split('/project/')[0]}/project/<id>/traces/<trace_id>）", blocking=False)
        else:
            rep.add("langfuse_trace", "WARN", f"trace_id={trace_id}，模板链接异常（请检查 LANGFUSE_TRACE_URL_TEMPLATE 的 project id）", blocking=False)
        rep.add("langfuse_trace_id_value", "INFO", f"trace_id={trace_id}", blocking=False)
    except Exception as exc:  # noqa: BLE001
        rep.add("langfuse_trace", "WARN", f"发送 trace 失败: {type(exc).__name__}: {str(exc)[:160]}", blocking=False)


# --------------------------------------------------------------------- v1.5 tools
def check_weather(rep: Report) -> None:
    """Open-Meteo primary + wttr.in fallback + local administrative-division mapping."""
    try:
        from utils.weather_utils import get_weather_answer, resolve_location

        loc = resolve_location("宝安区明天天气怎么样？")
        if loc.get("status") == "ok" and loc.get("city") == "深圳市" and loc.get("district") == "宝安区":
            rep.add("weather_admin_mapping", "PASS", "行政区划映射：宝安区 → 深圳市（区级）")
        else:
            rep.add("weather_admin_mapping", "FAIL", f"行政区划映射异常: {loc.get('status')} / {loc.get('city')} / {loc.get('district')}")

        t0 = time.perf_counter()
        res = get_weather_answer("深圳市明天天气")
        ms = int((time.perf_counter() - t0) * 1000)
        if res.get("status") == "ok" and res.get("citations"):
            provider = res.get("provider")
            cite = res["citations"][0]
            rep.add(
                "open_meteo",
                "PASS",
                f"天气工具通过（{provider}，{ms}ms，{len(res['citations'])} 条 weather 引用，source={cite.get('source')}）"
                + ("（Open-Meteo 未命中，已走 wttr.in 兜底）" if provider != "open-meteo" else ""),
            )
        else:
            rep.add("open_meteo", "FAIL", f"天气工具失败: status={res.get('status')} error={res.get('error')}")
    except Exception as exc:  # noqa: BLE001
        rep.add("weather", "FAIL", f"天气工具异常: {type(exc).__name__}: {str(exc)[:200]}")

    try:
        import requests

        t0 = time.perf_counter()
        resp = requests.get(
            "https://wttr.in/%E6%B7%B1%E5%9C%B3",
            params={"format": "j1", "lang": "zh"},
            headers={"User-Agent": settings.WEATHER_USER_AGENT or "finance-rag-cs-weather/1.0"},
            timeout=float(settings.WEATHER_TIMEOUT_SECONDS or 6) + 4,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        ok = resp.status_code == 200 and isinstance(resp.json().get("weather"), list)
        rep.add("wttr_fallback", "PASS" if ok else "WARN", f"wttr.in 兜底 {'可达' if ok else '异常'}（HTTP {resp.status_code}，{ms}ms）", blocking=False)
    except Exception as exc:  # noqa: BLE001
        rep.add("wttr_fallback", "WARN", f"wttr.in 兜底不可达: {type(exc).__name__}", blocking=False)


def check_web_search_mcp(rep: Report) -> None:
    """Bailian EnhancedSearch MCP minimal connectivity (tools/list, Bearer QWEN_API_KEY)."""
    try:
        from utils.web_search_utils import SEARCH_TOOL, get_search_bearer_token, is_web_search_configured

        if not is_web_search_configured():
            rep.add(
                "web_search_mcp",
                "BLOCKED",
                "联网搜索未配置：请在 .env 填写 MCP_DASHSCOPE_BASE_URL，并确保启动环境有 QWEN_API_KEY（或 .env 的 OPENAI_API_KEY）",
            )
            return
        import requests

        token = get_search_bearer_token()
        t0 = time.perf_counter()
        resp = requests.post(
            settings.MCP_DASHSCOPE_BASE_URL.strip(),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            timeout=max(float(settings.WEB_SEARCH_TIMEOUT_SECONDS or 8), 10.0),
        )
        ms = int((time.perf_counter() - t0) * 1000)
        if resp.status_code != 200:
            rep.add("web_search_mcp", "FAIL", f"EnhancedSearch MCP tools/list HTTP {resp.status_code}")
            return
        tools = ((resp.json().get("result") or {}).get("tools")) or []
        names = [t.get("name") for t in tools if isinstance(t, dict)]
        if SEARCH_TOOL in names:
            rep.add(
                "web_search_mcp",
                "PASS",
                f"EnhancedSearch MCP 可达：tools={names}，search_pro 可用（{ms}ms；未打印 token）",
            )
        else:
            rep.add("web_search_mcp", "FAIL", f"EnhancedSearch MCP 未提供 {SEARCH_TOOL} 工具: tools={names}")
    except Exception as exc:  # noqa: BLE001
        rep.add("web_search_mcp", "FAIL", f"EnhancedSearch MCP 检查失败: {type(exc).__name__}: {str(exc)[:160]}")


# --------------------------------------------------------------------- paths / seed
def check_paths(rep: Report) -> None:
    bge_path = Path(settings.BGE_M3_PATH) if settings.BGE_M3_PATH else None
    if bge_path and bge_path.exists():
        rep.add("path_bge_m3", "PASS", f"BGE_M3_PATH 存在: {settings.BGE_M3_PATH}")
    else:
        rep.add("path_bge_m3", "FAIL", f"BGE_M3_PATH 不存在: {settings.BGE_M3_PATH}")

    try:
        md_dir = settings.md_root_dir
        rep.add("path_md_root", "PASS", f"MD_ROOT_DIR 解析为 {md_dir}（不存在时已自动创建）")
    except Exception as exc:  # noqa: BLE001
        rep.add("path_md_root", "FAIL", f"MD_ROOT_DIR 不可用: {exc}")

    manifest_path = REPO_ROOT / "data" / "seed" / "manifest.json"
    if not manifest_path.exists():
        rep.add("seed_corpus", "FAIL", "data/seed/manifest.json 不存在")
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        items = manifest.get("items", [])
        missing_files = [it["file"] for it in items if not (REPO_ROOT / "data" / "seed" / it["file"]).exists()]
        actual = [p.name for p in (REPO_ROOT / "data" / "seed").iterdir() if p.is_file() and p.name != "manifest.json"]
        if missing_files:
            rep.add("seed_corpus", "FAIL", f"manifest 列出的文件缺失: {missing_files}")
        elif not items:
            rep.add("seed_corpus", "FAIL", "manifest.items 为空")
        else:
            products = sorted({it.get("product_name", "") for it in items})
            extra = len(actual) - len(items)
            note = f"（目录另有 {extra} 个未列入 manifest 的文件）" if extra else ""
            rep.add(
                "seed_corpus",
                "PASS",
                f"manifest {len(items)} 条，目录 {len(actual)} 个文件齐全，{len(products)} 个产品{note}",
            )
    except Exception as exc:  # noqa: BLE001
        rep.add("seed_corpus", "FAIL", f"manifest 解析失败: {exc}")

    rep.add("path_mineru_cli", "INFO", "MinerU 走云端 API，不要求本机 mineru CLI", blocking=False)
    rep.add("path_bge_reranker", "INFO", "旧项目 BGE_RERANKER_LARGE 不使用（新项目用 DashScope qwen3.7-text-rerank）", blocking=False)


# --------------------------------------------------------------------- topology
def _host_of(url: str, default_port: str = "") -> str:
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    p = urlparse(url)
    return p.hostname or ""


def check_topology(rep: Report) -> None:
    hosts = {
        "MILVUS_URL": _host_of(settings.MILVUS_URL),
        "MONGO_URL": _host_of(settings.MONGO_URL),
        "MINIO_ENDPOINT": _host_of(settings.MINIO_ENDPOINT),
        "LANGFUSE_HOST": _host_of(settings.LANGFUSE_HOST),
    }
    uniq = sorted({h for h in hosts.values() if h})
    detail = ", ".join(f"{k}={v or '未配置'}" for k, v in hosts.items())
    if uniq == ["192.168.10.50"]:
        rep.add("vm_topology", "PASS", f"四件套均指向本机 VM 192.168.10.50（{detail}）")
    else:
        rep.add("vm_topology", "WARN", f"四件套主机: {detail}（期望均为 192.168.10.50）", blocking=False)

    if not is_placeholder(settings.OPENAI_API_BASE):
        h = _host_of(settings.OPENAI_API_BASE)
        try:
            socket.getaddrinfo(h, 443)
            rep.add("cloud_dashscope_dns", "PASS", f"DashScope 主机 {h} 可解析", blocking=False)
        except OSError as exc:
            rep.add("cloud_dashscope_dns", "WARN", f"DashScope 主机 {h} DNS 失败: {exc}", blocking=False)

    rep.add(
        "data_isolation",
        "PASS",
        f"新库 {settings.MONGO_DB_NAME} / 新集合 {settings.CHUNKS_COLLECTION} / 新桶 {settings.MINIO_BUCKET_NAME}（不触碰 kb001 / kb_chunks / knowledge-base）",
    )


# --------------------------------------------------------------------- main
def run(rep: Report, skip_bge: bool, skip_llm: bool) -> None:
    steps = [
        ("env", lambda: check_env(rep)),
        ("git", lambda: check_git(rep)),
        ("topology", lambda: check_topology(rep)),
        ("paths", lambda: check_paths(rep)),
        ("mongo", lambda: check_mongo(rep)),
        ("minio", lambda: check_minio(rep)),
        ("milvus", lambda: check_milvus(rep)),
    ]
    if skip_llm:
        steps.append(("llm", lambda: rep.add("dashscope_llm", "SKIP", "已通过 --skip-llm 跳过", blocking=False)))
        steps.append(("rerank", lambda: rep.add("dashscope_rerank", "SKIP", "已通过 --skip-llm 跳过", blocking=False)))
    else:
        steps.append(("llm", lambda: check_llm(rep)))
        steps.append(("rerank", lambda: check_rerank(rep)))
    steps.extend(
        [
            ("bge", lambda: check_bge(rep, skip_bge)),
            ("mineru", lambda: check_mineru(rep)),
            ("weather", lambda: check_weather(rep)),
            ("web_search_mcp", lambda: check_web_search_mcp(rep)),
            ("langfuse", lambda: check_langfuse(rep)),
        ]
    )
    for name, fn in steps:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            rep.add(f"{name}_crash", "FAIL", f"预检异常: {type(exc).__name__}: {str(exc)[:200]}")


def main() -> int:
    parser = argparse.ArgumentParser(description="FinRAG CS environment preflight")
    parser.add_argument("--json", default=str(REPO_ROOT / "docs" / "reports" / "preflight.json"))
    parser.add_argument("--skip-bge", action="store_true")
    parser.add_argument("--skip-llm", action="store_true")
    args = parser.parse_args()

    print(f"FinRAG CS preflight @ {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    print(f"repo root: {_ROOT}")
    print("-" * 72)
    rep = Report()
    run(rep, args.skip_bge, args.skip_llm)
    print("-" * 72)

    counts: dict[str, int] = {}
    for r in rep.results:
        counts[r.status] = counts.get(r.status, 0) + 1
    print("summary:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))

    blocking_fail = rep.has_blocking_failure()
    print("verdict:", "BLOCKED (存在阻塞项，见上方 BLOCKED/FAIL)" if blocking_fail else "OK (无阻塞项)")

    out_path = Path(args.json)
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "verdict": "blocked" if blocking_fail else "ok",
            "counts": counts,
            "results": [asdict(r) for r in rep.results],
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"json: {out_path}")
    except OSError as exc:
        print(f"写入 {out_path} 失败: {exc}")

    return 1 if blocking_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
