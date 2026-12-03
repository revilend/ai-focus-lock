import os

def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.strip() + "\n")

# --- YANGI QISM: Kod orqali chizilgan ikonka ---
write("app/src/main/res/drawable/ic_launcher.xml", """
<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    
    <!-- Tashqi doira fon (To'q ko'k: #1A1D24) -->
    <path
        android:fillColor="#1A1D24"
        android:pathData="M54,54m-50,0a50,50 0 1,1 100,0a50,50 0 1,1 -100,0"/>

    <!-- Asosiy qulf shakli (Oq: #FFFFFF) -->
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M42,48v-6c0,-6.6 5.4,-12 12,-12s12,5.4 12,12v6h3c2.2,0 4,1.8 4,4v22c0,2.2 -1.8,4 -4,4H39c-2.2,0 -4,-1.8 -4,-4V52c0,-2.2 1.8,-4 4,-4h3zM47,48h14v-6c0,-3.9 -3.1,-7 -7,-7s-7,3.1 -7,7v6z"/>

    <!-- AI belgisi - kichik uchqunlar (Ochiq ko'k: #58A6FF) -->
    <group android:translateX="65" android:translateY="38">
        <path
            android:fillColor="#58A6FF"
            android:pathData="M0,0L3,0L1.5,-3z"/>
    </group>
    <group android:translateX="75" android:translateY="48">
        <path
            android:fillColor="#58A6FF"
            android:pathData="M0,0L2.5,0L1.25,-2.5z"/>
    </group>

</vector>
""")
# -------------------------------------------------

# --- Davomi: Boshqa fayllar (AndroidManifest.xml, FocusLockService.kt, vb.) ---
# ... (Bu yerga avvalgi make_app.py kodlarini qo'y) ...
