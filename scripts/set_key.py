"""Paste your API key, press Enter, done.

Exists because ".env" is a file most Windows users cannot create with Notepad
without it turning into ".env.txt". This writes the file for you and then makes
one tiny real request to prove the key works.

    python scripts/set_key.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from oppintel.config import Settings  # noqa: E402
from oppintel.llm import DeepSeekClient, LLMError  # noqa: E402

ENV_PATH = ROOT / ".env"

TEMPLATE = """DEEPSEEK_API_KEY={key}
DEEPSEEK_BASE_URL=https://api.deepseek.com
OPPINTEL_MODEL=deepseek-chat
OPPINTEL_TEMPERATURE=0
OPPINTEL_MAX_TOKENS=900
OPPINTEL_PRICE_IN=0.27
OPPINTEL_PRICE_OUT=1.10
"""


def write_env(key: str) -> None:
    """Replace only the key line, keep everything else the user may have edited."""

    if ENV_PATH.exists():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
        replaced = False
        out = []
        for line in lines:
            if line.strip().startswith("DEEPSEEK_API_KEY="):
                out.append(f"DEEPSEEK_API_KEY={key}")
                replaced = True
            else:
                out.append(line)
        if not replaced:
            out.insert(0, f"DEEPSEEK_API_KEY={key}")
        ENV_PATH.write_text("\n".join(out) + "\n", encoding="utf-8")
    else:
        ENV_PATH.write_text(TEMPLATE.format(key=key), encoding="utf-8")


def verify(key: str) -> tuple[bool, str]:
    settings = Settings(api_key=key, max_tokens=24)
    client = DeepSeekClient(settings)
    try:
        result = client.chat(
            "You reply with JSON only.",
            'Reply with exactly {"ok": true} and nothing else.',
            json_mode=True,
        )
    except LLMError as exc:
        message = str(exc)
        if "401" in message:
            return False, "key 不对（服务器返回 401）。重新复制一次，注意不要带空格。"
        if "402" in message:
            return False, "账户余额不足（服务器返回 402）。去 platform.deepseek.com 充值几元钱。"
        if "404" in message:
            return False, f"地址或模型名不对（404）：{message[:120]}"
        return False, f"调用失败：{message[:200]}"
    return True, f"服务器已回复（{result.latency_ms:.0f} ms，消耗约 {result.prompt_tokens + result.completion_tokens} tokens）"


def main() -> int:
    print("=" * 60)
    print(" 第一步：去 https://platform.deepseek.com 注册并登录")
    print(" 第二步：左侧菜单 API keys -> 创建 -> 复制 sk- 开头的那串")
    print("=" * 60)
    print()
    key = input("把 key 粘贴到这里，然后按回车：").strip().strip('"').strip("'")

    if not key:
        print("\n[×] 什么都没输入。重新运行一次，粘贴后再回车。")
        return 1
    if not key.startswith("sk-"):
        print(f"\n[!] 这串不是 sk- 开头（当前开头：{key[:6]}），可能复制错了。仍然先按它写入。")
    if " " in key:
        print("\n[!] key 里有空格，已自动去掉。")
        key = key.replace(" ", "")

    write_env(key)
    print(f"\n[ok] 已写入 {ENV_PATH}")

    print("[..] 正在用这个 key 发一个最小请求测试……")
    ok, message = verify(key)
    if ok:
        print(f"[ok] {message}")
        print("\n成功了。下一步运行：")
        print("  python -m oppintel.cli doctor")
        return 0

    print(f"\n[×] {message}")
    print("修好之后重新运行： python scripts/set_key.py")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
