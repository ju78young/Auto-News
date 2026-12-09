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

    /** 내려받아 설치 화면을 연다. (UI 스레드 아님) */
    fun downloadAndInstall(ctx: Context, url: String) {
        val dir = File(ctx.cacheDir, "updates").apply { mkdirs() }
        val apk = File(dir, "NewsDesk_update.apk")
        if (apk.exists()) apk.delete()
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.instanceFollowRedirects = true
        conn.setRequestProperty("User-Agent", "NewsDesk-Android")
        conn.connectTimeout = 30_000
        conn.readTimeout = 120_000
        if (conn.responseCode !in 200..299) throw IllegalStateException("APK 내려받기 실패(${conn.responseCode})")
        conn.inputStream.use { input -> apk.outputStream().use { output -> input.copyTo(output, 256 * 1024) } }
        if (apk.length() < 100_000) throw IllegalStateException("내려받은 APK 가 비어 있습니다.")
        val uri: Uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", apk)
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        ctx.startActivity(intent)
    }
}
