package com.newsdesk.app

import android.content.SharedPreferences
import android.webkit.JavascriptInterface
import android.webkit.WebView
import org.json.JSONObject
import java.util.concurrent.Executors

/**
 * 웹 화면(window.NewsDeskNative)에서 부르는 네이티브 기능.
 * 결과는 window.NDNativeEvent(type, payload) 로 돌려준다.
 *
 * v2.2.3 — 브리지는 WebView 전체에 붙어 있으므로, 권한 있는 기능은 현재 페이지가
 * 설정된 서버와 같은 출처(또는 내장 file:///android_asset/)일 때만 실행한다.
 * 임의의 제3자 페이지·다른 주소로 넘어간 화면에서는 거부하고 안내 이벤트를 보낸다.
 */
class NativeBridge(
    private val activity: MainActivity,
    private val web: WebView,
    private val prefs: SharedPreferences,
    private val reload: () -> Unit
) {
    private val io = Executors.newFixedThreadPool(3)
    private val auth = GoogleAuth(activity, prefs)

    /* ---------------- v2.2.3 — 신뢰 오리진 가드 ---------------- */
    private fun trusted(type: String?): Boolean {
        if (activity.isTrustedPage()) return true
        if (type != null) {
            emit(type, JSONObject().put("ok", false)
                .put("message", "신뢰할 수 없는 화면에서는 이 기능을 사용할 수 없습니다."))
        }
        return false
    }

    /* ---------------- 기본 정보 ---------------- */
    @JavascriptInterface
    fun appVersion(): String = BuildConfig.VERSION_NAME

    @JavascriptInterface
    fun platform(): String = "android"

    @JavascriptInterface
    fun getServerUrl(): String = if (activity.isTrustedPage()) prefs.getString("server_url", "").orEmpty() else ""

    @JavascriptInterface
    fun setServerUrl(url: String) {
        if (!trusted(null)) return
        activity.applyServer(url)
    }

    @JavascriptInterface
    fun clearServerUrl() {
        if (!trusted(null)) return
        activity.applyServer(null)
    }

    @JavascriptInterface
    fun currentMode(): String = if (getServerUrl().isBlank()) "offline" else "server"

    /* ---------------- 구글 ---------------- */
    @JavascriptInterface
    fun googleStatus(): String =
        if (activity.isTrustedPage()) auth.statusJson()
        else JSONObject().put("configured", false).put("connected", false).toString()

    @JavascriptInterface
    fun getGoogleClientId(): String = if (activity.isTrustedPage()) auth.clientId() else ""

    @JavascriptInterface
    fun setGoogleClientId(id: String) {
        if (!trusted("google")) return
        auth.setClientId(id)
        emit("google", JSONObject().put("ok", true).put("message", "클라이언트 ID를 저장했습니다.")
            .put("status", JSONObject(auth.statusJson())))
    }

    @JavascriptInterface
    fun googleSignIn() {
        if (!trusted("google")) return
        auth.signIn { ok, message ->
            emit("google", JSONObject()
                .put("ok", ok)
                .put("message", message)
                .put("status", JSONObject(auth.statusJson())))
        }
    }

    @JavascriptInterface
    fun googleSignOut() {
        if (!trusted("google")) return
        auth.signOut()
        emit("google", JSONObject().put("ok", true).put("message", "연결을 해제했습니다.")
            .put("status", JSONObject(auth.statusJson())))
    }

    /* ---------------- 드라이브 백업 ---------------- */
    @JavascriptInterface
    fun backupToDrive(payload: String) {
        if (!trusted("backup")) return
        io.execute {
            try {
                val at = DriveClient(auth).saveBackup(payload)
                emit("backup", JSONObject().put("ok", true).put("at", at))
            } catch (e: Exception) {
                emit("backup", JSONObject().put("ok", false).put("message", e.message ?: "백업 실패"))
            }
        }
    }

    @JavascriptInterface
    fun restoreFromDrive() {
        if (!trusted("restore")) return
        io.execute {
            try {
                val data = DriveClient(auth).loadBackup()
                emit("restore", if (data == null)
                    JSONObject().put("ok", false).put("message", "드라이브에 백업이 없습니다.")
                else JSONObject().put("ok", true).put("data", data))
            } catch (e: Exception) {
                emit("restore", JSONObject().put("ok", false).put("message", e.message ?: "복원 실패"))
            }
        }
    }

    /* ---------------- 업데이트 ---------------- */
    @JavascriptInterface
    fun checkUpdate() {
        if (!trusted("update")) return
        io.execute {
            try {
                emit("update", UpdateManager.check().toJson().put("ok", true))
            } catch (e: Exception) {
                emit("update", JSONObject().put("ok", false).put("message", e.message ?: "확인 실패"))
            }
        }
    }

    @JavascriptInterface
    fun installUpdate(apkUrl: String) {
        if (!trusted("updateInstalled")) return
        io.execute {
            try {
                // UpdateManager 가 HTTPS·github.com·Auto-News 릴리즈 경로·.apk 를 엄격히 검증한다
                UpdateManager.downloadAndInstall(activity, apkUrl)
                emit("updateInstalled", JSONObject().put("ok", true))
            } catch (e: Exception) {
                emit("updateInstalled", JSONObject().put("ok", false).put("message", e.message ?: "설치 실패"))
            }
        }
    }

    /* ---------------- 도우미 ---------------- */
    private fun emit(type: String, payload: JSONObject) {
        val js = "window.NDNativeEvent&&window.NDNativeEvent(${JSONObject.quote(type)},$payload)"
        web.post { web.evaluateJavascript(js, null) }
    }
}
