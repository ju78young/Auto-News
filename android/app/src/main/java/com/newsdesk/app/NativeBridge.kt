package com.newsdesk.app

import android.content.SharedPreferences
import android.webkit.JavascriptInterface
import android.webkit.WebView
import org.json.JSONObject
import java.util.concurrent.Executors

/**
 * 웹 화면(window.NewsDeskNative)에서 부르는 네이티브 기능.
 * 결과는 window.NDNativeEvent(type, payload) 로 돌려준다.
 */
class NativeBridge(
    private val activity: MainActivity,
    private val web: WebView,
    private val prefs: SharedPreferences,
    private val reload: () -> Unit
) {
    private val io = Executors.newFixedThreadPool(3)
    private val auth = GoogleAuth(activity, prefs)

    /* ---------------- 기본 정보 ---------------- */
    @JavascriptInterface
    fun appVersion(): String = BuildConfig.VERSION_NAME

    @JavascriptInterface
    fun platform(): String = "android"

    @JavascriptInterface
    fun getServerUrl(): String = prefs.getString("server_url", "").orEmpty()

    @JavascriptInterface
    fun setServerUrl(url: String) {
        activity.applyServer(url)
    }

    @JavascriptInterface
    fun clearServerUrl() {
        activity.applyServer(null)
    }

    @JavascriptInterface
    fun currentMode(): String = if (getServerUrl().isBlank()) "offline" else "server"

    /* ---------------- 구글 ---------------- */
    @JavascriptInterface
    fun googleStatus(): String = auth.statusJson()

    @JavascriptInterface
    fun getGoogleClientId(): String = auth.clientId()

    @JavascriptInterface
    fun setGoogleClientId(id: String) {
        auth.setClientId(id)
        emit("google", JSONObject().put("ok", true).put("message", "클라이언트 ID를 저장했습니다.")
            .put("status", JSONObject(auth.statusJson())))
    }

    @JavascriptInterface
    fun googleSignIn() {
        auth.signIn { ok, message ->
            emit("google", JSONObject()
                .put("ok", ok)
                .put("message", message)
                .put("status", JSONObject(auth.statusJson())))
        }
    }

    @JavascriptInterface
    fun googleSignOut() {
        auth.signOut()
        emit("google", JSONObject().put("ok", true).put("message", "연결을 해제했습니다.")
            .put("status", JSONObject(auth.statusJson())))
    }

    /* ---------------- 드라이브 백업 ---------------- */
    @JavascriptInterface
    fun backupToDrive(payload: String) {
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
        io.execute {
            try {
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
