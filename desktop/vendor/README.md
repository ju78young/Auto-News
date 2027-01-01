# desktop/vendor — 외부 의존성 없는 vendored 라이브러리

## matchum.py — 오프라인 한국어 맞춤법 검사

- 원본: https://github.com/sjw0328/matchum (MIT License, `LICENSE` 동봉)
- 가져온 커밋: `d9fb2ae6bf2be336bd3fae3544859ef7e6b1369c` (2026-12-27)
- 라이선스: MIT — Copyright (c) 2026 sjw0328
- 구성: `matchum.py` 단일 파일 · Python 표준 라이브러리만 사용(`pip` 의존성 0개) · 규칙 1,202개
- 네트워크 호출 없음: 글은 이 PC의 서버(`POST /api/spellcheck`) 안에서만 검사된다(외부 전송 0회).
- 포터블·설치판에는 `build_pc.APP_SUBPACKAGES`(vendor)로 `app/vendor/`에 그대로 복사된다.
- 업데이트할 때는 위 저장소의 `matchum.py`·`LICENSE`를 이 폴더에 덮어쓰고 이 커밋 값을 갱신한다.
