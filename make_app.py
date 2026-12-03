from pathlib import Path

root = Path(".")

build_gradle = """plugins {
    id 'com.android.application'
    id 'org.jetbrains.kotlin.android'
}

android {
    namespace 'uz.revilend.aifocuslock'
    compileSdk 34

    defaultConfig {
        applicationId "uz.revilend.aifocuslock"
        minSdk 26
        targetSdk 34
        versionCode 3
        versionName "1.0.2"

        buildConfigField "String", "BACKEND_URL", "\\"https://ai-focus-lock-backend.vercel.app\\""
        buildConfigField "String", "SUPABASE_URL", "\\"https://ycaptqjgbznlyjxutqva.supabase.co\\""
        buildConfigField "String", "SUPABASE_ANON_KEY", "\\"sb_publishable_x0mvBy5G_8YPfNNgOZ4gxw_zTY9I4Iw\\""
        buildConfigField "String", "GITHUB_REPO", "\\"revilend/ai-focus-lock\\""
    }

    signingConfigs {
        release {
            def ksFile = file("../release.jks")
            if (ksFile.exists()) {
                storeFile ksFile
                storePassword System.getenv("KEYSTORE_PASSWORD")
                keyAlias System.getenv("KEY_ALIAS")
                keyPassword System.getenv("KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            minifyEnabled false
            signingConfig signingConfigs.release
            proguardFiles getDefaultProguardFile('proguard-android-optimize.txt'), 'proguard-rules.pro'
        }
    }

    buildFeatures {
        buildConfig true
    }

    compileOptions {
        sourceCompatibility JavaVersion.VERSION_17
        targetCompatibility JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = '17'
    }
}

dependencies {
    implementation 'androidx.core:core-ktx:1.13.1'
    implementation 'androidx.appcompat:appcompat:1.7.0'
    implementation 'com.google.android.material:material:1.12.0'
    implementation 'com.squareup.okhttp3:okhttp:4.12.0'
    implementation 'org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1'
    implementation 'io.noties.markwon:core:4.6.2'
}
"""

strings_xml = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="app_name">FocusLock AI</string>
</resources>
"""

(root / "app/build.gradle").write_text(build_gradle, encoding="utf-8")
(root / "app/src/main/res/values/strings.xml").write_text(strings_xml, encoding="utf-8")
print("Updated app/build.gradle and strings.xml")
