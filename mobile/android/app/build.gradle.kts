plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Verze APK = verze Aladina z vydání (ALADIN_VERSION=2.159.1 → versionCode 2159001).
// Android aktualizaci nainstaluje, jen když versionCode neklesá.
val aladinVerze = (System.getenv("ALADIN_VERSION") ?: "").removePrefix("v")
val casti = aladinVerze.split(".").mapNotNull { it.toIntOrNull() }
val kodVerze = if (casti.size == 3) casti[0] * 1_000_000 + casti[1] * 1_000 + casti[2] else 2

// Podpis trvalým klíčem z GitHub Secrets (instalacky.yml, android.yml). Bez něj
// (sestavení na vlastním počítači) ladicí klíč — taková APK se ale přes vydanou
// nenainstaluje, Android pozná jiný podpis.
val klic = System.getenv("ANDROID_KEYSTORE_FILE")?.takeIf { file(it).exists() }

android {
    namespace = "io.github.itbrno.claudehub"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.itbrno.claudehub"
        minSdk = 26                 // WebView s ES2020, tedy vše, co hub v JS používá
        targetSdk = 35
        versionCode = kodVerze
        versionName = aladinVerze.ifEmpty { "2.1.0" }
    }

    signingConfigs {
        if (klic != null) {
            create("aladin") {
                storeFile = file(klic)
                storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (klic != null) "aladin" else "debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { viewBinding = false }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    // Čtečka QR bez Google Play services — telefon nemusí mít Play Store.
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
}
