# Auto-News Android 앱 빌드

`docs/` 의 웹앱을 `assets/www` 로 복사해 넣고 Gradle 로 APK 를 만든다.

## 빠른 빌드 (디버그)

```bash
python3 android/build_apk.py
# 결과: dist/NewsDesk_Android_v2.2.3.apk  (디버그 키 서명)
```

## 릴리즈 서명 (v2.2.3 부터 필수)

릴리즈 빌드는 **키스토어와 비밀번호를 저장소에 커밋하지 않는다.** 아래 4개 값을
환경변수 또는 Gradle 속성(`-P이름=값` / `gradle.properties`)으로 넘긴다.

| 값 | 의미 |
|---|---|
| `NEWSDESK_KEYSTORE_PATH` | 릴리즈 키스토어 파일 경로 (`.jks` / `.keystore`) |
| `NEWSDESK_KEYSTORE_PASSWORD` | 키스토어 비밀번호 |
| `NEWSDESK_KEY_ALIAS` | 키 별칭 |
| `NEWSDESK_KEY_PASSWORD` | 키 비밀번호 |

```bash
NEWSDESK_KEYSTORE_PATH="$HOME/keys/newsdesk-release.jks" \
NEWSDESK_KEYSTORE_PASSWORD='...' \
NEWSDESK_KEY_ALIAS='newsdesk' \
NEWSDESK_KEY_PASSWORD='...' \
python3 android/build_apk.py --release
```

키스토어가 없으면 먼저 만든다(비밀번호는 안전하게 보관).

```bash
keytool -genkeypair -v -keystore "$HOME/keys/newsdesk-release.jks" \
  -alias newsdesk -keyalg RSA -keysize 2048 -validity 10000
```

- 릴리즈 빌드(`:app:assembleRelease` 등)에 위 4개 값이 없거나 키스토어 파일이 없으면
  **Gradle 이 설정 오류로 빌드를 멈춘다.**
- 로컬 시험 빌드에서만 디버그 키 서명을 허용하려면:

```bash
python3 android/build_apk.py --release --allow-debug-signing
# 또는: ./gradlew :app:assembleRelease -PallowDebugSigning=true
```

> `--allow-debug-signing` / `-PallowDebugSigning=true` 로 만든 APK 는 **정식 배포용이 아니다**
> (Android Debug 인증서로 서명되어 Play 배포·정식 업데이트에 쓸 수 없다).

## 보안 설정 메모 (v2.2.3)

- `AndroidManifest.xml` 의 `android:allowBackup="false"` — 폰 백업으로 앱 설정·토큰이 새지 않게 한다.
- WebView JS 브리지(`NewsDeskNative`)의 권한 있는 호출(`setServerUrl`, `restoreFromDrive`,
  `installUpdate`, 구글 로그인·드라이브 백업 등)은 **현재 페이지가 내장 화면(`file:///android_asset/`)
  또는 저장된 서버 주소와 같은 출처**일 때만 실행된다.
- `installUpdate(apkUrl)` 은 `https://github.com/ju78young/Auto-News/releases/.../*.apk`
  (HTTPS · `github.com`) 와 GitHub 객체 저장소로의 HTTPS 리다이렉트만 허용한다.
