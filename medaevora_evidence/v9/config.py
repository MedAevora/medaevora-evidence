"""Secure local Studio V9 configuration (Multi-LLM, API keys, Institution WebVPN/CARSI & Onboarding state)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..settings import env
from ..access import KEYS as ACCESS_KEYS, PROVIDERS, home as access_home

STUDIO_DIR = Path(env("STATE_DIR") or Path.home() / ".metasearch").expanduser()
CONFIG_FILE = STUDIO_DIR / "studio_config.json"

ALL_KEY_NAMES = (
    "LLM_API_KEY",
    "MINIMAX_API_KEY",
    "DEEPSEEK_API_KEY",
    "QWEN_API_KEY",
    "ZHIPU_API_KEY",
    "MOONSHOT_API_KEY",
    "DOUBAO_API_KEY",
    "QIANFAN_API_KEY",
    "CUSTOM_LLM_API_KEY",
    "NCBI_EMAIL",
    "NCBI_API_KEY",
    "ELSEVIER_API_KEY",
    "ELSEVIER_INST_TOKEN",
    "WOS_API_KEY",
    "WOS_EXPANDED_API_KEY",
    "UNPAYWALL_EMAIL",
    "OPENALEX_API_KEY",
)

LLM_PROVIDERS: dict[str, dict[str, Any]] = {
    "minimax_cn": {
        "label": "MiniMax 国内官方 (api.minimaxi.com)",
        "base_url": "https://api.minimaxi.com/v1",
        "models": ["MiniMax-M2.5", "MiniMax-M2.7", "MiniMax-M4", "MiniMax-Text-01"],
        "key_name": "MINIMAX_API_KEY",
    },
    "minimax_io": {
        "label": "MiniMax 国际版 (api.minimax.io)",
        "base_url": "https://api.minimax.io/v1",
        "models": ["MiniMax-M2.5", "MiniMax-M2.7", "MiniMax-M4"],
        "key_name": "MINIMAX_API_KEY",
    },
    "deepseek": {
        "label": "DeepSeek 深度求索 (api.deepseek.com)",
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "key_name": "DEEPSEEK_API_KEY",
    },
    "qwen": {
        "label": "通义千问 Qwen · 阿里云百炼 (dashscope.aliyuncs.com)",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen-plus", "qwen-max", "qwen-turbo", "qwen3-235b-a22b"],
        "key_name": "QWEN_API_KEY",
    },
    "zhipu": {
        "label": "智谱清言 GLM · BigModel (open.bigmodel.cn)",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "models": ["glm-4-plus", "glm-4.5", "glm-4-flash", "glm-z1-flash"],
        "key_name": "ZHIPU_API_KEY",
    },
    "moonshot": {
        "label": "Kimi / Moonshot 月之暗面 (api.moonshot.cn)",
        "base_url": "https://api.moonshot.cn/v1",
        "models": ["kimi-k2-0711-preview", "moonshot-v1-32k", "moonshot-v1-128k"],
        "key_name": "MOONSHOT_API_KEY",
    },
    "doubao": {
        "label": "字节豆包 · 火山方舟 Ark (ark.cn-beijing.volces.com)",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "models": ["doubao-1-5-pro-32k-250115", "deepseek-v3-250324"],
        "key_name": "DOUBAO_API_KEY",
    },
    "qianfan": {
        "label": "百度千帆 ERNIE (qianfan.baidubce.com)",
        "base_url": "https://qianfan.baidubce.com/v2",
        "models": ["ernie-4.5-turbo-128k", "ernie-x1-turbo-32k"],
        "key_name": "QIANFAN_API_KEY",
    },
    "custom": {
        "label": "OpenAI / 自定义兼容接口 (Ollama / OneAPI / OpenRouter)",
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-4o", "gpt-4.1", "o3-mini"],
        "key_name": "CUSTOM_LLM_API_KEY",
    },
}

MINIMAX_ENDPOINTS = {
    "cn": {"label": LLM_PROVIDERS["minimax_cn"]["label"], "base_url": LLM_PROVIDERS["minimax_cn"]["base_url"]},
    "global": {"label": LLM_PROVIDERS["minimax_io"]["label"], "base_url": LLM_PROVIDERS["minimax_io"]["base_url"]},
}
MINIMAX_MODELS = LLM_PROVIDERS["minimax_cn"]["models"]

INSTITUTION_PRESETS = {
    "lzu_vpn": {
        "label": "兰州大学 WebVPN / 统一身份认证 (推荐：vpn.lzu.edu.cn)",
        "entry": "https://vpn.lzu.edu.cn/",
        "origins": ["https://vpn.lzu.edu.cn", "https://webvpna.lzu.edu.cn", "https://sso.lzu.edu.cn", "https://www.lzu.edu.cn", "https://lib.lzu.edu.cn"],
    },
    "lzu_carsi": {
        "label": "兰州大学 CARSI 联邦认证 (ds.carsi.edu.cn)",
        "entry": "https://ds.carsi.edu.cn/",
        "origins": ["https://ds.carsi.edu.cn", "https://sso.lzu.edu.cn", "https://www.lzu.edu.cn", "https://lib.lzu.edu.cn"],
    },
    "lzu_lib": {
        "label": "兰州大学图书馆电子资源 (lib.lzu.edu.cn)",
        "entry": "https://lib.lzu.edu.cn/",
        "origins": ["https://lib.lzu.edu.cn", "https://www.lzu.edu.cn", "https://vpn.lzu.edu.cn", "https://sso.lzu.edu.cn"],
    },
    "direct": {
        "label": "校园网直连 / 个人网络 (无统一代理)",
        "entry": "https://pubmed.ncbi.nlm.nih.gov/",
        "origins": [],
    },
    "custom": {
        "label": "其他高校 / 医院机构 (自定义 WebVPN / CARSI / 图书馆入口)",
        "entry": "https://ds.carsi.edu.cn/",
        "origins": [],
    },
}


def _default_config() -> dict[str, Any]:
    return {
        "version": 9,
        "workspace": str(Path.home() / "MetaSearchProjects"),
        "llm": {
            "provider": "minimax_cn",
            "base_url": "https://api.minimaxi.com/v1",
            "model": "MiniMax-M2.5",
        },
        "minimax": {
            "base_url": "https://api.minimaxi.com/v1",
            "model": "MiniMax-M2.5",
        },
        "institution": {
            "preset": "lzu_vpn",
            "label": INSTITUTION_PRESETS["lzu_vpn"]["label"],
            "entry": INSTITUTION_PRESETS["lzu_vpn"]["entry"],
            "custom_origins": [],
            "db_urls": {},
        },
        "secrets": {},
        "onboarding": {
            "completed": False,
            "env_checked": False,
            "minimax_verified": False,
            "llm_verified": False,
            "browser_logged_in": False,
            "last_db_check": None,
        },
        "db_channels": {
            "pubmed": "api",
            "embase": "browser",
            "cochrane": "browser",
            "wos": "browser",
            "scopus": "browser",
            "cnki": "browser",
            "wanfang": "browser",
            "vip": "browser",
            "sinomed": "browser",
            "yiigle": "browser",
        },
    }


def _ensure_dir() -> None:
    STUDIO_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        try:
            STUDIO_DIR.chmod(0o700)
        except OSError:
            pass


def load_config(*, create_state: bool = True) -> dict[str, Any]:
    if create_state:
        _ensure_dir()
    base = _default_config()
    if CONFIG_FILE.exists() and not CONFIG_FILE.is_symlink():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k in ("version", "workspace"):
                    if k in data:
                        base[k] = data[k]
                for sect in ("llm", "minimax", "institution", "secrets", "onboarding", "db_channels"):
                    if isinstance(data.get(sect), dict):
                        base[sect].update(data[sect])
                # Sync legacy minimax dict into llm if llm wasn't explicitly set
                if "llm" not in data and isinstance(data.get("minimax"), dict):
                    base["llm"]["base_url"] = base["minimax"].get("base_url") or base["llm"]["base_url"]
                    base["llm"]["model"] = base["minimax"].get("model") or base["llm"]["model"]
                    if "minimax.io" in base["llm"]["base_url"]:
                        base["llm"]["provider"] = "minimax_io"
                # Keep minimax synced with llm for callers reading minimax
                base["minimax"]["base_url"] = base["llm"]["base_url"]
                base["minimax"]["model"] = base["llm"]["model"]
                if base["institution"].get("entry") == "https://webvpn.lzu.edu.cn/":
                    base["institution"]["entry"] = "https://vpn.lzu.edu.cn/"
                if base["institution"].get("entry") == "https://ds.carsi.edu.cn/secure/":
                    base["institution"]["entry"] = "https://ds.carsi.edu.cn/"
        except (OSError, ValueError):
            pass
    return base


def save_config(cfg: dict[str, Any]) -> dict[str, Any]:
    _ensure_dir()
    if isinstance(cfg.get("llm"), dict):
        cfg.setdefault("minimax", {})
        cfg["minimax"]["base_url"] = cfg["llm"].get("base_url", cfg["minimax"].get("base_url", ""))
        cfg["minimax"]["model"] = cfg["llm"].get("model", cfg["minimax"].get("model", ""))
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    if os.name != "nt":
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
    os.replace(tmp, CONFIG_FILE)
    if os.name != "nt":
        try:
            CONFIG_FILE.chmod(0o600)
        except OSError:
            pass
    return cfg


def get_secret(name: str) -> str:
    if name not in ALL_KEY_NAMES:
        raise ValueError(f"Unknown secret key: {name}")
    env_val = os.getenv(name, "").strip()
    if env_val:
        return env_val
    cfg = load_config()
    val = str(cfg.get("secrets", {}).get(name, "")).strip()
    if val:
        return val
    if name in ACCESS_KEYS:
        try:
            from ..access import SERVICE, backend
            kr_val = backend().get_password(SERVICE, name)
            if kr_val and kr_val.strip():
                return kr_val.strip()
        except Exception:
            pass
    return ""


def set_secret(name: str, value: str) -> None:
    if name not in ALL_KEY_NAMES:
        raise ValueError(f"Unknown secret key: {name}")
    cfg = load_config()
    if value.strip():
        cfg["secrets"][name] = value.strip()
        if name in ACCESS_KEYS:
            try:
                from ..access import SERVICE, backend
                backend().set_password(SERVICE, name, value.strip())
            except Exception:
                pass
    else:
        cfg["secrets"].pop(name, None)
    save_config(cfg)


def active_llm_key(provider_id: str | None = None) -> str:
    cfg = load_config()
    pid = provider_id or cfg.get("llm", {}).get("provider") or "minimax_cn"
    key_name = LLM_PROVIDERS.get(pid, {}).get("key_name", "MINIMAX_API_KEY")
    return get_secret(key_name) or get_secret("LLM_API_KEY") or get_secret("MINIMAX_API_KEY")


def mask_secret(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 8:
        return "*" * len(val)
    return f"{val[:4]}...{val[-4:]}"


def public_config_view() -> dict[str, Any]:
    cfg = load_config()
    keys_status = {}
    for k in ALL_KEY_NAMES:
        v = get_secret(k)
        keys_status[k] = {
            "configured": bool(v),
            "masked": mask_secret(v) if not k.endswith("EMAIL") else v,
        }
    llm_cfg = cfg.get("llm", {})
    pid = llm_cfg.get("provider") or "minimax_cn"
    cur_key = active_llm_key(pid)
    return {
        "workspace": cfg["workspace"],
        "llm": {
            "provider": pid,
            "base_url": llm_cfg.get("base_url", "https://api.minimaxi.com/v1"),
            "model": llm_cfg.get("model", "MiniMax-M2.5"),
            "api_key_configured": bool(cur_key),
            "api_key_masked": mask_secret(cur_key),
        },
        "minimax": {
            "base_url": cfg["minimax"]["base_url"],
            "model": cfg["minimax"]["model"],
            "api_key_configured": bool(cur_key),
            "api_key_masked": mask_secret(cur_key),
        },
        "llm_providers": LLM_PROVIDERS,
        "institution": cfg["institution"],
        "onboarding": cfg["onboarding"],
        "db_channels": cfg["db_channels"],
        "keys": keys_status,
        "presets": {k: {"label": v["label"], "entry": v["entry"]} for k, v in INSTITUTION_PRESETS.items()},
        "minimax_endpoints": MINIMAX_ENDPOINTS,
        "minimax_models": MINIMAX_MODELS,
    }


def active_browser_profile() -> Path:
    cfg = load_config()
    preset = cfg.get("institution", {}).get("preset") or "default"
    safe = "".join(c for c in preset if c.isalnum() or c in ("_", "-")) or "default"
    v2_prof = STUDIO_DIR / "v2" / "profiles" / safe
    if safe in PROVIDERS and v2_prof.exists():
        p = v2_prof
    else:
        p = STUDIO_DIR / "profiles" / safe
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        try:
            p.chmod(0o700)
        except OSError:
            pass
    return p


def ensure_workspace() -> Path:
    cfg = load_config()
    ws = Path(env("WORKSPACE") or cfg["workspace"]).expanduser().resolve()
    ws.mkdir(parents=True, exist_ok=True)
    return ws
