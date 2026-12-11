package ai.stage11.familiar

import android.app.Application

class FamiliarApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Familiar.init(this)
    }
}
