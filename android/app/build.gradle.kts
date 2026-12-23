import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// 구글 OAuth 클라이언트 ID 는 코드에 넣지 않는다.
// android/oauth.properties(깃 제외) 또는 NEWSDESK_GOOGLE_CLIENT_ID 환경변수에서 읽는다.
fun googleClientId(): String {
    System.getenv("NEWSDESK_GOOGLE_CLIENT_ID")?.takeIf { it.isNotBlank() }?.let { return it }
    val f = rootProject.file("oauth.properties")
    if (f.exists()) {
        val p = Properties()
        f.inputStream().use { p.load(it) }
        return p.getProperty("google_client_id", "")
    }
    return ""
}

android {
    namespace = "com.newsdesk.app"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.newsdesk.app"
        minSdk = 26
        targetSdk = 34
        versionCode = (System.getenv("NEWSDESK_VERSION_CODE") ?: "10").toInt()
        versionName = System.getenv("NEWSDESK_VERSION_NAME") ?: "2.1.0"
        buildConfigField("String", "GOOGLE_CLIENT_ID", "\"${googleClientId()}\"")
    }

    buildFeatures { buildConfig = true }

    buildTypes {
        debug {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("debug")
        }
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("debug")
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    signingConfigs {
        getByName("debug") {
            val candidates = listOfNotNull(
                System.getenv("NEWSDESK_KEYSTORE"),
                System.getenv("HOME")?.let { "$it/.android/debug.keystore" },
                "/workspace/.android/debug.keystore"
            )
            candidates.map { File(it) }.firstOrNull { it.exists() }?.let {
                storeFile = it
                storePassword = "android"
                keyAlias = "androiddebugkey"
                keyPassword = "android"
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.12.0")
    implementation("androidx.activity:activity-ktx:1.8.2")
    implementation("androidx.browser:browser:1.7.0")
}
