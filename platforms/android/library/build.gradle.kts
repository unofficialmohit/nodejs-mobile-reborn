plugins {
    id("com.android.library")
}

// Built by engine/additions/tools/mobile/build-android.sh: <abi>/libnode.so and include/.
val runtime = rootProject.file("../../build/android")
val abis = listOf("arm64-v8a", "armeabi-v7a", "x86_64")
    .filter { runtime.resolve("$it/libnode.so").exists() }

android {
    namespace = "nodejs.mobile.reborn"
    compileSdk = 36
    // The NDK that also builds libnode.so.
    ndkVersion = providers.gradleProperty("ndkVersion").getOrElse("29.0.14206865")

    defaultConfig {
        minSdk = 24
        consumerProguardFiles("consumer-rules.pro")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += abis }
        // Otherwise every app would have to use the compileSdk from above, or a newer one.
        aarMetadata { minCompileSdk = 24 }
        externalNativeBuild {
            cmake { arguments += listOf("-DANDROID_STL=c++_static", "-DRUNTIME_DIR=$runtime") }
        }
    }

    externalNativeBuild {
        cmake { path = file("src/main/cpp/CMakeLists.txt") }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }

    // The same script tests both platforms.
    sourceSets { getByName("androidTest").assets.directories += "../../../tests/on-device" }
}

dependencies {
    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
}

tasks.named("preBuild") {
    doFirst {
        check(abis.isNotEmpty()) { "No libnode.so in $runtime. README.md says how to build it." }
    }
}
