package com.newsdesk.app

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * 앱 내 자동 업데이트 — GitHub Releases 의 `NewsDesk_Android_v*.apk` 를 내려받아 설치 화면을 띄운다.
 * (설치 확인은 안드로이드가 직접 받는다. 다른 앱은 건드리지 않는다.)
 */
object UpdateManager {

    private const val REPO = "ju78young/Auto-News"
    private const val API_LATEST = "https://api.github.com/repos/$REPO/releases/latest"

    // v2.2.3 — installUpdate(apkUrl) 은 이 저장소의 GitHub 릴리즈 APK 주소만 허용한다.
    private const val GITHUB_HOST = "github.com"
    private val RELEASE_PATH_PREFIXES = listOf(
        "/ju78young/Auto-News/releases/download/",
        "/ju78young/Auto-News/releases/",
    )
    // GitHub 가 릴리즈 자산을 넘겨주는 객체 저장소 호스트(HTTPS 만 허용)
    private val ASSET_HOSTS = setOf(
        "objects.githubusercontent.com",
        "github-releases.githubusercontent.com",
        "release-assets.githubusercontent.com",
    )
    private const val MAX_REDIRECTS = 5
    private const val MAX_APK_BYTES = 200L * 1024 * 1024
    private const val MIN_APK_BYTES = 100_000L
    private const val BAD_URL_MESSAGE =
        "허용되지 않는 업데이트 주소입니다. GitHub 릴리즈(Auto-News)의 HTTPS APK 주소만 설치할 수 있습니다."

    data class Info(
        val current: String,
        val latest: String,
        val updateAvailable: Boolean,
        val apkUrl: String,
        val notes: String,
        val size: Long
    ) {
        fun toJson(): JSONObject = JSONObject()
            .put("current", current)
            .put("latest", latest)
            .put("updateAvailable", updateAvailable)
            .put("apkUrl", apkUrl)
            .put("notes", notes.take(800))
            .put("size", size)
    }

    fun check(current: String = BuildConfig.VERSION_NAME): Info {
        val conn = URL(API_LATEST).openConnection() as HttpURLConnection
        conn.setRequestProperty("Accept", "application/vnd.github+json")
        conn.setRequestProperty("User-Agent", "NewsDesk-Android/$current")
        conn.connectTimeout = 20_000
        conn.readTimeout = 20_000
        val code = conn.responseCode
        val text = (if (code in 200..299) conn.inputStream else conn.errorStream)
            ?.bufferedReader()?.use { it.readText() }.orEmpty()
        if (code !in 200..299) throw IllegalStateException("릴리즈를 확인할 수 없습니다($code). 저장소 공개 여부를 확인하세요.")
        val json = JSONObject(text)
        val tag = json.optString("tag_name").removePrefix("v").removePrefix("V")
        var apkUrl = ""
        var size = 0L
        val assets = json.optJSONArray("assets")
        if (assets != null) {
            for (i in 0 until assets.length()) {
                val a = assets.getJSONObject(i)
                val name = a.optString("name")
                if (name.endsWith(".apk", ignoreCase = true)) {
                    apkUrl = a.optString("browser_download_url")
                    size = a.optLong("size")
                    if (name.contains("Android", ignoreCase = true)) break
                }
            }
        }
        // 허용된 GitHub 릴리즈 주소가 아니면 설치 버튼을 내보내지 않는다
        if (apkUrl.isNotBlank() && !isAllowedReleaseUrl(apkUrl)) apkUrl = ""
        return Info(current, tag, isNewer(tag, current) && apkUrl.isNotBlank(), apkUrl,
            json.optString("body"), size)
    }

    private fun isNewer(latest: String, current: String): Boolean {
        fun parts(v: String) = Regex("\\d+").findAll(v).map { it.value.toIntOrNull() ?: 0 }.toList()
        val a = parts(latest); val b = parts(current)
        for (i in 0 until maxOf(a.size, b.size)) {
            val x = a.getOrElse(i) { 0 }; val y = b.getOrElse(i) { 0 }
            if (x != y) return x > y
        }
        return false
    }

    /* ---------------- v2.2.3 — 업데이트 주소 검증 ---------------- */

    private fun parseHttpsUri(raw: String): Uri {
        if (raw.isBlank()) throw IllegalArgumentException(BAD_URL_MESSAGE)
        if (raw.any { it.code < 0x20 || it.code == 0x7f || it.isWhitespace() }) {
            throw IllegalArgumentException(BAD_URL_MESSAGE)
        }
        val uri = Uri.parse(raw)
        if (!"https".equals(uri.scheme, ignoreCase = true)) throw IllegalArgumentException(BAD_URL_MESSAGE)
        if (!uri.userInfo.isNullOrEmpty()) throw IllegalArgumentException(BAD_URL_MESSAGE)
        val port = uri.port
        if (port != -1 && port != 443) throw IllegalArgumentException(BAD_URL_MESSAGE)
        if (uri.host.isNullOrBlank()) throw IllegalArgumentException(BAD_URL_MESSAGE)
        return uri
    }

    /** https://github.com/ju78young/Auto-News/releases/... 의 .apk 주소인지 확인한다. */
    fun isAllowedReleaseUrl(raw: String): Boolean = try {
        validateReleaseUrl(raw)
        true
    } catch (_: Exception) {
        false
    }

    fun validateReleaseUrl(raw: String): Uri {
        val uri = parseHttpsUri(raw)
        if (!GITHUB_HOST.equals(uri.host, ignoreCase = true)) throw IllegalArgumentException(BAD_URL_MESSAGE)
        val path = uri.path ?: throw IllegalArgumentException(BAD_URL_MESSAGE)
        if (path.contains("..") || path.contains("\\")) throw IllegalArgumentException(BAD_URL_MESSAGE)
        if (!path.endsWith(".apk", ignoreCase = true)) throw IllegalArgumentException(BAD_URL_MESSAGE)
        if (RELEASE_PATH_PREFIXES.none { path.startsWith(it) }) throw IllegalArgumentException(BAD_URL_MESSAGE)
        return uri
    }

    /** 리다이렉트 대상 — GitHub 릴리즈 원본 주소이거나 GitHub 객체 저장소(HTTPS)만 허용한다. */
    private fun validateRedirectTarget(location: String, base: Uri): Uri {
        val resolved = try {
            URL(URL(base.toString()), location).toString()
        } catch (_: Exception) {
            throw IllegalStateException(BAD_URL_MESSAGE)
        }
        val uri = try {
            parseHttpsUri(resolved)
        } catch (_: Exception) {
            throw IllegalStateException(BAD_URL_MESSAGE)
        }
        val host = (uri.host ?: "").lowercase()
        if (host == GITHUB_HOST) return validateReleaseUrl(resolved)
        if (ASSET_HOSTS.contains(host)) return uri
        throw IllegalStateException(BAD_URL_MESSAGE)
    }

    /** 내려받아 설치 화면을 연다. (UI 스레드 아님) — 주소가 허용 범위를 벗어나면 예외로 거부한다. */
    fun downloadAndInstall(ctx: Context, url: String) {
        // 허용된 GitHub 릴리즈 APK 주소만 — 아니면 열기 전에 명확한 오류로 거부한다
        var target = validateReleaseUrl(url)
        val dir = File(ctx.cacheDir, "updates").apply { mkdirs() }
        val apk = File(dir, "NewsDesk_update.apk")
        if (apk.exists()) apk.delete()
        try {
            var redirects = 0
            var ready: HttpURLConnection? = null
            while (true) {
                val c = URL(target.toString()).openConnection() as HttpURLConnection
                c.instanceFollowRedirects = false          // 리다이렉트는 직접 검증하며 따라간다
                c.setRequestProperty("User-Agent", "NewsDesk-Android")
                c.connectTimeout = 30_000
                c.readTimeout = 120_000
                val code = c.responseCode
                if (code in 300..399) {
                    val location = c.getHeaderField("Location")
                    c.disconnect()
                    if (location.isNullOrBlank()) throw IllegalStateException("APK 내려받기 실패(리다이렉트 주소 없음)")
                    redirects += 1
                    if (redirects > MAX_REDIRECTS) throw IllegalStateException("APK 내려받기 실패(리다이렉트가 너무 많습니다)")
                    target = validateRedirectTarget(location, target)
                    continue
                }
                if (code !in 200..299) {
                    c.disconnect()
                    throw IllegalStateException("APK 내려받기 실패($code)")
                }
                ready = c
                break
            }
            val conn = ready ?: throw IllegalStateException("APK 내려받기 실패")
            val declared = conn.contentLengthLong
            if (declared > MAX_APK_BYTES) {
                conn.disconnect()
                throw IllegalStateException("APK 파일이 너무 큽니다.")
            }
            var total = 0L
            conn.inputStream.use { input ->
                apk.outputStream().use { output ->
                    val buf = ByteArray(256 * 1024)
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        total += n
                        if (total > MAX_APK_BYTES) throw IllegalStateException("APK 파일이 너무 큽니다.")
                        output.write(buf, 0, n)
                    }
                }
            }
            conn.disconnect()
            if (total < MIN_APK_BYTES || apk.length() < MIN_APK_BYTES) {
                throw IllegalStateException("내려받은 APK 가 비어 있습니다.")
            }
        } catch (e: Exception) {
            try { if (apk.exists()) apk.delete() } catch (_: Exception) {
            }
            throw e
        }
        val uri: Uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", apk)
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        ctx.startActivity(intent)
    }
}
