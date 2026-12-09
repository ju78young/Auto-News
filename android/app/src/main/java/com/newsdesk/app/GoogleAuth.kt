package com.newsdesk.app

import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.net.Uri
import androidx.browser.customtabs.CustomTabsIntent
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.ServerSocket
import java.net.URL
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import java.util.concurrent.Executors

/**
 * 구글 OAuth 2.0 (설치형 앱 / PKCE, 클라이언트 비밀키 없음).
 *
 * - 리디렉션은 루프백(http://127.0.0.1:<임의포트>/oauth2redirect) — 데스크톱 앱 클라이언트 ID 하나로 PC와 폰이 같이 쓴다.
 * - Custom Tabs 로 동의 화면을 열고, 돌아온 code 를 토큰으로 바꾼다.
 * - 리프레시 토큰은 앱 전용 SharedPreferences 에만 저장한다(깃·로그에 남기지 않음).
 */
class GoogleAuth(
    private val ctx: Context,
    private val prefs: SharedPreferences
) {
    companion object {
        private const val AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
        private const val TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
        private const val SCOPE = "https://www.googleapis.com/auth/drive.file email"
    }

    private val io = Executors.newSingleThreadExecutor()

    /** 빌드에 넣은 값보다, 폰 설정에서 입력한 값을 우선한다(재빌드 없이 같은 PC용 클라이언트 ID 사용). */
    fun clientId(): String =
        prefs.getString("client_id", "")?.takeIf { it.isNotBlank() } ?: BuildConfig.GOOGLE_CLIENT_ID

    fun setClientId(id: String) = prefs.edit().putString("client_id", id.trim()).apply()

    val configured: Boolean get() = clientId().isNotBlank()
    val connected: Boolean get() = !prefs.getString("refresh_token", null).isNullOrBlank()
    val email: String get() = prefs.getString("email", "").orEmpty()

    fun statusJson(): String = JSONObject()
        .put("configured", configured)
        .put("connected", connected)
        .put("email", email)
        .toString()

    fun signIn(onDone: (Boolean, String) -> Unit) {
        if (!configured) {
            onDone(false, "구글 클라이언트 ID가 빌드에 없습니다. android/oauth.properties 또는 NEWSDESK_GOOGLE_CLIENT_ID 로 넣어 주세요.")
            return
        }
        io.execute {
            try {
                val verifier = randomToken(64)
                val challenge = sha256Base64(verifier)
                val state = randomToken(16)
                val server = ServerSocket(0, 1, java.net.InetAddress.getByName("127.0.0.1"))
                val port = server.localPort
                val redirect = "http://127.0.0.1:$port/oauth2redirect"
                val url = AUTH_ENDPOINT + "?" + listOf(
                    "client_id" to clientId(),
                    "redirect_uri" to redirect,
                    "response_type" to "code",
                    "scope" to SCOPE,
                    "access_type" to "offline",
                    "prompt" to "consent",
                    "state" to state,
                    "code_challenge" to challenge,
                    "code_challenge_method" to "S256"
                ).joinToString("&") { (k, v) -> "$k=" + urlEncode(v) }

                val intent = Intent(ctx, OAuthReturnActivity::class.java)
                intent.putExtra("auth_url", url)
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                ctx.startActivity(intent)

                server.soTimeout = 180_000
                val socket = server.accept()
                val reader = BufferedReader(InputStreamReader(socket.getInputStream(), "UTF-8"))
                val requestLine = reader.readLine().orEmpty()
                val query = Uri.parse("http://x/" + requestLine.split(" ").getOrElse(1) { "/" }).getQueryParameter("code")
                val gotState = Uri.parse("http://x/" + requestLine.split(" ").getOrElse(1) { "/" }).getQueryParameter("state")
                val out = socket.getOutputStream()
                val body = "<html><meta charset='utf-8'><body style='font-family:sans-serif;text-align:center;padding-top:80px'>" +
                    "<h2>뉴스 데스크</h2><p>구글 연결이 끝났습니다. 앱으로 돌아가세요.</p></body></html>"
                out.write(("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: ${body.toByteArray().size}\r\nConnection: close\r\n\r\n$body").toByteArray())
                out.flush()
                socket.close()
                server.close()

                if (query.isNullOrBlank()) {
                    onDone(false, "구글 로그인이 취소되었습니다.")
                    return@execute
                }
                if (gotState != state) {
                    onDone(false, "보안 확인(state)이 맞지 않습니다. 다시 시도해 주세요.")
                    return@execute
                }
                val token = exchange(query, verifier, redirect)
                prefs.edit()
                    .putString("refresh_token", token.optString("refresh_token"))
                    .putString("access_token", token.optString("access_token"))
                    .putLong("expires_at", System.currentTimeMillis() + token.optLong("expires_in", 3600) * 1000)
                    .apply()
                val info = fetchUserInfo(token.optString("access_token"))
                prefs.edit().putString("email", info).apply()
                onDone(true, info.ifBlank { "연결됨" })
            } catch (e: Exception) {
                onDone(false, "구글 연결 실패: ${e.message}")
            }
        }
    }

    fun signOut() {
        prefs.edit().remove("refresh_token").remove("access_token").remove("expires_at").remove("email").apply()
    }

    /** 유효한 액세스 토큰(없거나 만료면 리프레시). */
    @Synchronized
    fun accessToken(): String? {
        val now = System.currentTimeMillis()
        val cached = prefs.getString("access_token", null)
        val exp = prefs.getLong("expires_at", 0L)
        if (!cached.isNullOrBlank() && exp > now + 60_000) return cached
        val refresh = prefs.getString("refresh_token", null) ?: return null
        val payload = "client_id=${urlEncode(clientId())}" +
            "&refresh_token=${urlEncode(refresh)}&grant_type=refresh_token"
        val res = postForm(TOKEN_ENDPOINT, payload) ?: return null
        val token = res.optString("access_token")
        if (token.isBlank()) return null
        prefs.edit()
            .putString("access_token", token)
            .putLong("expires_at", now + res.optLong("expires_in", 3600) * 1000)
            .apply()
        return token
    }

    private fun exchange(code: String, verifier: String, redirect: String): JSONObject {
        val payload = "code=${urlEncode(code)}&client_id=${urlEncode(BuildConfig.GOOGLE_CLIENT_ID)}" +
            "&code_verifier=${urlEncode(verifier)}&grant_type=authorization_code" +
            "&redirect_uri=${urlEncode(redirect)}"
        return postForm(TOKEN_ENDPOINT, payload) ?: JSONObject()
    }

    private fun postForm(url: String, payload: String): JSONObject? {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
        conn.doOutput = true
        conn.connectTimeout = 20_000
        conn.readTimeout = 20_000
        OutputStreamWriter(conn.outputStream, "UTF-8").use { it.write(payload) }
        val text = (if (conn.responseCode in 200..299) conn.inputStream else conn.errorStream)
            ?.bufferedReader()?.use { it.readText() }.orEmpty()
        return try {
            JSONObject(text)
        } catch (e: Exception) {
            null
        }
    }

    private fun fetchUserInfo(token: String): String {
        if (token.isBlank()) return ""
        return try {
            val conn = URL("https://www.googleapis.com/oauth2/v3/userinfo").openConnection() as HttpURLConnection
            conn.setRequestProperty("Authorization", "Bearer $token")
            conn.connectTimeout = 15_000
            val text = conn.inputStream.bufferedReader().use { it.readText() }
            JSONObject(text).optString("email")
        } catch (e: Exception) {
            ""
        }
    }

    private fun randomToken(len: Int): String {
        val bytes = ByteArray(len)
        SecureRandom().nextBytes(bytes)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)
    }

    private fun sha256Base64(text: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(text.toByteArray())
        return Base64.getUrlEncoder().withoutPadding().encodeToString(digest)
    }

    private fun urlEncode(v: String): String = URLEncoder.encode(v, "UTF-8")
}
