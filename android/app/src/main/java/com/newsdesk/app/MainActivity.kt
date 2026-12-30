package com.newsdesk.app

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.view.ViewGroup
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback

/**
 * 뉴스 데스크 — 안드로이드 껍데기.
 *
 * 두 가지로 쓴다.
 *  1) 사내망 PC 서버 접속: http://192.168.x.x:8765 를 그대로 띄운다(모든 기능·실데이터).
 *  2) 오프라인 내장 화면: assets/www 의 같은 웹앱을 띄운다(브라우저 저장소 데모).
 * 네이티브 기능(구글 로그인·드라이브 백업·앱 업데이트·서버 주소)은 NativeBridge 로 노출한다.
 */
class MainActivity : ComponentActivity() {

    lateinit var webView: WebView
        private set
    lateinit var bridge: NativeBridge
        private set

    private val prefs by lazy { getSharedPreferences("newsdesk", MODE_PRIVATE) }

    /** 현재 WebView 에 로드된 문서 주소 — onPageStarted·방문 기록 갱신 때마다 바뀐다(v2.2.3 브리지 신뢰 검사). */
    @Volatile
    private var currentUrl: String = ""

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        webView = WebView(this)
        setContentView(webView, ViewGroup.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        webView.setBackgroundColor(Color.parseColor("#eef1f5"))

        with(webView.settings) {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            allowFileAccess = true
            allowContentAccess = true
            loadWithOverviewMode = true
            useWideViewPort = true
            textZoom = 100
            mediaPlaybackRequiresUserGesture = false
            cacheMode = WebSettings.LOAD_DEFAULT
            userAgentString = userAgentString + " NewsDeskAndroid/" + BuildConfig.VERSION_NAME
        }

        webView.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                if (url != null) currentUrl = url
                super.onPageStarted(view, url, favicon)
            }

            override fun doUpdateVisitedHistory(view: WebView?, url: String?, isReload: Boolean) {
                if (url != null) currentUrl = url
                super.doUpdateVisitedHistory(view, url, isReload)
            }

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val uri = request.url
                return when (uri.scheme) {
                    "http", "https", "file" -> false
                    else -> {
                        try {
                            startActivity(Intent(Intent.ACTION_VIEW, uri))
                        } catch (_: Exception) {
                        }
                        true
                    }
                }
            }
        }
        webView.webChromeClient = object : WebChromeClient() {
            override fun onConsoleMessage(msg: android.webkit.ConsoleMessage): Boolean = true
        }

        bridge = NativeBridge(this, webView, prefs, ::loadStart)
        webView.addJavascriptInterface(bridge, "NewsDeskNative")

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (webView.canGoBack()) webView.goBack() else finish()
            }
        })

        loadStart()
    }

    /* ---------------- v2.2.3 — 신뢰 오리진 확인 ---------------- */
    /** 현재 페이지가 내장 화면(file:///android_asset/) 또는 설정된 서버 주소와 같은 출처인지 확인한다. */
    fun isTrustedPage(): Boolean = isTrustedPageUrl(currentUrl)

    fun isTrustedPageUrl(raw: String?): Boolean {
        if (raw.isNullOrBlank()) return false
        val u = try { Uri.parse(raw) } catch (_: Exception) { return false }
        val scheme = (u.scheme ?: "").lowercase()
        val host = (u.host ?: "").lowercase()
        if (scheme == "file") {
            val p = u.path ?: return false
            return p.startsWith("/android_asset/")
        }
        // 앱이 직접 제공하는 가상 출처(WebViewAssetLoader)도 내장 화면으로 인정한다
        if (host == "appassets.androidplatform.net" && (scheme == "http" || scheme == "https")) return true
        val server = prefs.getString("server_url", "")?.trim().orEmpty()
        if (server.isEmpty()) return false
        val s = try { Uri.parse(server) } catch (_: Exception) { return false }
        return sameOrigin(u, s)
    }

    private fun sameOrigin(a: Uri, b: Uri): Boolean {
        val sa = (a.scheme ?: "").lowercase()
        val sb = (b.scheme ?: "").lowercase()
        if (sa.isEmpty() || sa != sb) return false
        val ha = (a.host ?: "").lowercase()
        val hb = (b.host ?: "").lowercase()
        if (ha.isEmpty() || ha != hb) return false
        return effectivePort(a) == effectivePort(b)
    }

    private fun effectivePort(u: Uri): Int {
        if (u.port != -1) return u.port
        return when ((u.scheme ?: "").lowercase()) {
            "http" -> 80
            "https" -> 443
            else -> -1
        }
    }

    /** 서버 주소가 저장돼 있으면 그 주소를, 없으면 내장 화면을 연다. */
    fun loadStart() {
        val server = prefs.getString("server_url", "")?.trim().orEmpty()
        if (server.isNotEmpty()) webView.loadUrl(server) else openOffline()
    }

    fun openOffline() = webView.loadUrl("file:///android_asset/www/index.html")

    /** 서버 주소 저장 후 다시 불러오기 (UI 스레드에서 호출). */
    fun applyServer(url: String?) {
        runOnUiThread {
            if (url.isNullOrBlank()) {
                prefs.edit().remove("server_url").apply()
                openOffline()
            } else {
                val fixed = normalizeServerUrl(url)
                prefs.edit().putString("server_url", fixed).apply()
                webView.loadUrl(fixed)
            }
        }
    }

    private fun normalizeServerUrl(raw: String): String {
        var u = raw.trim()
        if (!u.startsWith("http://") && !u.startsWith("https://")) u = "http://$u"
        if (!u.endsWith("/")) u += "/"
        return u
    }

    override fun onDestroy() {
        try {
            webView.destroy()
        } catch (_: Exception) {
        }
        super.onDestroy()
    }
}
