# -*- coding: utf-8 -*-
"""desktop/demo_samples.py → docs/demo_samples.js 내보내기 (v2.1.2).

브라우저 정적/클라우드 모드(sync.js makeLocalApi)에서도 같은 예시 기사 50건을
채울 수 있도록 파이썬 원본 데이터를 JS 전역으로 내보낸다.
  사용: python3 tests/gen_demo_samples_js.py
"""
from __future__ import annotations

import importlib.util
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "desktop", "demo_samples.py")
OUT = os.path.join(ROOT, "docs", "demo_samples.js")


def load():
    spec = importlib.util.spec_from_file_location("demo_samples", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    mod = load()
    payload = {"samples": mod.DEMO_SAMPLES, "cg": mod.DEMO_CG_SAMPLES}
    js = (
        "/* 자동 생성 — desktop/demo_samples.py 원본. 수정은 tests/gen_demo_samples_js.py 로 다시 내보낸다. */\n"
        "(function (global) {\n"
        "  'use strict';\n"
        "  global.ND_DEMO_SAMPLES = " + json.dumps(payload["samples"], ensure_ascii=False).replace("</", "<\\/") + ";\n"
        "  global.ND_DEMO_CG_SAMPLES = " + json.dumps(payload["cg"], ensure_ascii=False).replace("</", "<\\/") + ";\n"
        "})(window);\n"
    )
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(js)
    print(f"wrote {OUT} — samples={len(payload['samples'])} cg={len(payload['cg'])} bytes={len(js.encode('utf-8'))}")


if __name__ == "__main__":
    main()
