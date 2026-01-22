import streamlit as st
import polars as pl
import plotly.express as px
import plotly.graph_objects as go
import time
import firebase_admin
from firebase_admin import credentials, firestore
import os
from datetime import datetime

# --- 1. KONFIGURASI HALAMAN ---
st.set_page_config(
    page_title="NILM AI Dashboard", 
    page_icon="⚡", 
    layout="wide",
    initial_sidebar_state="expanded"
)

DATABASE_NAME = "gass"

# --- 2. CSS CUSTOM (CYBERPUNK VISUALS) ---
st.markdown("""
<style>
    .stApp {
        background-color: #050505;
        background-image: radial-gradient(#1a1a1a 1px, transparent 1px);
        background-size: 20px 20px;
    }
    .neon-card {
        background: rgba(25, 25, 35, 0.6);
        border: 1px solid rgba(0, 255, 255, 0.1);
        border-radius: 12px;
        padding: 15px;
        box-shadow: 0 0 10px rgba(0, 0, 0, 0.5);
        backdrop-filter: blur(10px);
        text-align: center;
        transition: all 0.3s ease;
    }
    .neon-card:hover {
        transform: translateY(-5px);
        box-shadow: 0 0 20px rgba(0, 255, 255, 0.3);
    }
    .metric-label { color: #8899A6; font-size: 10px; text-transform: uppercase; letter-spacing: 1px; }
    .metric-value { color: #FFFFFF; font-size: 26px; font-weight: 700; font-family: 'Courier New', monospace; text-shadow: 0 0 8px rgba(255, 255, 255, 0.5); }
    .metric-sub { font-size: 10px; margin-top: 4px; font-weight: bold; }
    
    /* Warna Text Neon */
    .text-cyan { color: #00E5FF !important; text-shadow: 0 0 8px #00E5FF; }
    .text-purple { color: #D500F9 !important; text-shadow: 0 0 8px #D500F9; }
    .text-green { color: #00E676 !important; text-shadow: 0 0 8px #00E676; }
    .text-red { color: #FF1744 !important; text-shadow: 0 0 8px #FF1744; }
    .text-yellow { color: #FFEA00 !important; text-shadow: 0 0 8px #FFEA00; }
    .text-gold { color: #FFD700 !important; text-shadow: 0 0 8px #FFD700; }
    
    /* Box Khusus Ekonomi */
    .eco-box {
        border-left: 1px solid #333;
        padding: 10px;
        text-align: center;
    }
</style>
""", unsafe_allow_html=True)

# --- 3. KONEKSI CLOUD ---
@st.cache_resource
def init_db():
    if not firebase_admin._apps:
        cred = None
        if os.path.exists("firestore_key.json"):
            cred = credentials.Certificate("firestore_key.json")
        else:
            try:
                if hasattr(st, "secrets") and "gcp_service_account" in st.secrets:
                    key_dict = dict(st.secrets["gcp_service_account"])
                    cred = credentials.Certificate(key_dict)
            except Exception: pass
        if cred is None:
            st.error("❌ Login Gagal.")
            st.stop()
        firebase_admin.initialize_app(cred)
    try:
        return firestore.client(database_id=DATABASE_NAME)
    except TypeError:
        from google.cloud import firestore as google_fs
        return google_fs.Client(database=DATABASE_NAME)

try:
    db = init_db()
except Exception as e:
    st.error(f"Database Error: {e}")
    st.stop()

# --- 4. SIDEBAR (ADVANCED SETTINGS) ---
st.sidebar.header("💰 TARIF & PARAMETER")

# Pilihan Golongan Tarif PLN
opsi_tarif = {
    "R1 900VA (RTM)": 1352.00,
    "R1 1300VA - 2200VA": 1444.70,
    "R2 3500VA - 5500VA": 1699.53,
    "P1 Kantor/Pemerintah": 1500.00,
    "Custom (Manual)": 0
}
pilihan = st.sidebar.selectbox("Golongan Listrik", list(opsi_tarif.keys()), index=1)

if pilihan == "Custom (Manual)":
    tarif = st.sidebar.number_input("Input Tarif (Rp/kWh)", value=1444.70)
else:
    tarif = opsi_tarif[pilihan]
    st.sidebar.markdown(f"**Tarif Aktif:** Rp {tarif:,.2f} /kWh")

# Parameter Simulasi
st.sidebar.markdown("---")
st.sidebar.subheader("📊 Simulasi Pemakaian")
jam_nyala = st.sidebar.slider("Durasi Nyala (Jam/Hari)", 1, 24, 8)
faktor_emisi = 0.87 # kgCO2 per kWh (Rata-rata Grid Jamali)

st.sidebar.markdown("---")
limit_data = st.sidebar.slider("Jendela Data (Titik)", 50, 500, 100)

# --- 5. HELPER FUNCTION ---
def load_data():
    try:
        docs = db.collection('monitoring_listrik')\
                 .order_by('timestamp', direction=firestore.Query.DESCENDING)\
                 .limit(limit_data).stream()
        data = [d.to_dict() for d in docs]
        if not data: return None
        cleaned_data = []
        for d in data:
            if 'timestamp' in d and d['timestamp']:
                dt = d['timestamp']
                if hasattr(dt, 'to_datetime'): dt = dt.to_datetime()
                if hasattr(dt, 'replace'): dt = dt.replace(tzinfo=None)
                d['timestamp'] = dt
            cleaned_data.append(d)
        return pl.DataFrame(cleaned_data).sort("timestamp")
    except Exception: return None

def custom_card(label, value, sub_text, sub_color="text-cyan"):
    st.markdown(f"""
    <div class="neon-card">
        <div class="metric-label">{label}</div>
        <div class="metric-value">{value}</div>
        <div class="metric-sub {sub_color}">{sub_text}</div>
    </div>
    """, unsafe_allow_html=True)

# --- 6. UI UTAMA ---
st.markdown("<h2 style='text-align: center; color: white; text-shadow: 0 0 10px cyan; margin-bottom: 20px;'>⚡ INTELLIGENT ENERGY CORE</h2>", unsafe_allow_html=True)

placeholder = st.empty()

while True:
    with placeholder.container():
        unique_key = str(time.time())
        df = load_data()
        
        if df is None or df.height < 2:
            st.warning("📡 CONNECTING TO SATELLITE...")
            time.sleep(2)
            continue
            
        last = df.row(-1, named=True)
        v_watt = last.get('watt', 0)
        
        # --- ANALISIS EKONOMI MENDALAM ---
        # 1. Cost Rate (Biaya berjalan per jam)
        kwh_per_hour = v_watt / 1000
        cost_per_hour = kwh_per_hour * tarif
        
        # 2. Proyeksi Bulanan (Berdasarkan Slider)
        est_monthly_cost = cost_per_hour * jam_nyala * 30
        
        # 3. Analisis Lingkungan (Carbon Footprint)
        # Faktor Emisi: 0.87 kg CO2/kWh (Grid Jawa-Bali)
        co2_per_hour = kwh_per_hour * faktor_emisi 
        co2_monthly = co2_per_hour * jam_nyala * 30 # kgCO2

        # 4. Analisis "Vampire Power" (Pemborosan Standby)
        is_standby = "StandBy" in last.get('label_ai', '')
        vampire_cost_year = 0
        vampire_msg = "Device Active"
        vampire_color = "#444"
        
        if is_standby:
            # Jika alat standby 24 jam x 365 hari, berapa yang terbuang?
            vampire_cost_year = (v_watt / 1000) * tarif * 24 * 365
            vampire_msg = "⚠️ VAMPIRE DETECTED"
            vampire_color = "#FF1744"

        # --- DATA TEKNIS ---
        v_amp = last.get('ampere', 0)
        v_volt = last.get('volt', 0)
        v_var = last.get('var', 0)
        v_pf = last.get('pf', 0)

        volt_status = "STABIL" if 210 <= v_volt <= 230 else "UNSTABLE"
        volt_c = "text-green" if volt_status == "STABIL" else "text-red"
        pf_status = "EFFICIENT" if v_pf >= 0.85 else "POOR"
        pf_c = "text-green" if v_pf >= 0.85 else "text-yellow"

        # --- ROW 1: SENSOR DATA ---
        c1, c2, c3, c4, c5 = st.columns(5)
        with c1: custom_card("ACTIVE LOAD", f"{v_watt:.1f}", "WATT", "text-cyan")
        with c2: custom_card("CURRENT", f"{v_amp:.2f}", "AMPERE", "text-purple")
        with c3: custom_card("VOLTAGE", f"{v_volt:.0f}", volt_status, volt_c)
        with c4: custom_card("REACTIVE", f"{v_var:.1f}", "VAR", "text-yellow")
        with c5: custom_card("EFFICIENCY", f"{v_pf:.2f}", pf_status, pf_c)

        st.markdown("<br>", unsafe_allow_html=True)

        # --- ROW 2: VISUALIZATION ---
        col_chart, col_ai, col_gauge = st.columns([2, 1, 1])

        with col_chart:
            st.markdown("<h5 style='color: #00E5FF; text-align:center'>📈 LIVE CONSUMPTION</h5>", unsafe_allow_html=True)
            fig_line = px.area(df.to_pandas(), x="timestamp", y="watt", color_discrete_sequence=["#00E5FF"])
            fig_line.update_layout(
                plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)',
                margin=dict(l=10, r=10, t=30, b=10), height=280,
                xaxis=dict(showgrid=False), yaxis=dict(showgrid=True, gridcolor='#333')
            )
            st.plotly_chart(fig_line, use_container_width=True, key=f"line_{unique_key}")

        with col_ai:
            st.markdown("<h5 style='color: #D500F9; text-align:center'>🤖 AI STATUS</h5>", unsafe_allow_html=True)
            df_pie = df.group_by("label_ai").len()
            fig_pie = px.pie(
                df_pie.to_pandas(), values="len", names="label_ai", hole=0.6,
                color="label_ai",
                color_discrete_map={
                    "HighLoad_Mode": "#FF1744", "Comfort_Mode": "#FFEA00",
                    "Productivity_Mode": "#00E5FF", "StandBy_Mode": "#2979FF", "Away": "#424242"
                }
            )
            fig_pie.update_layout(
                plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)',
                margin=dict(l=0, r=0, t=20, b=20), height=280, showlegend=False
            )
            short_label = last.get('label_ai', '-').split('_')[0][:8]
            fig_pie.add_annotation(text=short_label, x=0.5, y=0.5, font_size=14, font_color="white", showarrow=False)
            st.plotly_chart(fig_pie, use_container_width=True, key=f"pie_{unique_key}")

        with col_gauge:
            st.markdown("<h5 style='color: #00E676; text-align:center'>⚙️ POWER FACTOR</h5>", unsafe_allow_html=True)
            fig_gauge = go.Figure(go.Indicator(
                mode = "gauge+number", value = v_pf,
                domain = {'x': [0, 1], 'y': [0, 1]},
                gauge = {
                    'axis': {'range': [0, 1], 'tickcolor': "white"},
                    'bar': {'color': "#00E676"},
                    'bgcolor': "rgba(0,0,0,0)",
                    'borderwidth': 2, 'bordercolor': "#333",
                    'steps': [
                        {'range': [0, 0.7], 'color': 'rgba(255, 23, 68, 0.3)'},
                        {'range': [0.7, 0.85], 'color': 'rgba(255, 234, 0, 0.3)'},
                        {'range': [0.85, 1], 'color': 'rgba(0, 230, 118, 0.3)'}
                    ]
                }
            ))
            fig_gauge.update_layout(paper_bgcolor='rgba(0,0,0,0)', font={'color': "white"}, margin=dict(l=20, r=20, t=30, b=20), height=280)
            st.plotly_chart(fig_gauge, use_container_width=True, key=f"gauge_{unique_key}")

        # --- ROW 3: ECONOMIC & ECOLOGICAL SUITE (NEW!) ---
        st.markdown("---")
        st.markdown("<h4 style='color: #FFD700;'>🌍 ECONOMIC & ECOLOGICAL IMPACT</h4>", unsafe_allow_html=True)
        
        # Container Khusus Ekonomi
        with st.container():
            k1, k2, k3, k4 = st.columns(4)
            
            # 1. Proyeksi Bulanan
            with k1: 
                st.markdown(f"""
                <div class="eco-box">
                    <p style="color:#888; font-size:11px; margin:0;">ESTIMASI BULANAN</p>
                    <h3 style="color:#FFD700; margin:5px 0;">Rp {est_monthly_cost:,.0f}</h3>
                    <p style="color:#555; font-size:10px;">Asumsi: {jam_nyala} jam/hari</p>
                </div>
                """, unsafe_allow_html=True)
                
            # 2. Jejak Karbon
            with k2:
                st.markdown(f"""
                <div class="eco-box">
                    <p style="color:#888; font-size:11px; margin:0;">JEJAK KARBON (CO2)</p>
                    <h3 style="color:#EEE; margin:5px 0;">{co2_monthly:.1f} <span style="font-size:14px">kg</span></h3>
                    <p style="color:#555; font-size:10px;">Emisi PLTU (0.87 kg/kWh)</p>
                </div>
                """, unsafe_allow_html=True)
                
            # 3. Analisis Pemborosan (Vampire Power)
            val_waste_display = f"Rp {vampire_cost_year:,.0f}" if is_standby else "OPTIMAL"
            color_waste = "#FF1744" if is_standby else "#00E676"
            
            with k3:
                st.markdown(f"""
                <div class="eco-box" style="border-color: {color_waste};">
                    <p style="color:{color_waste}; font-size:11px; margin:0; font-weight:bold;">{vampire_msg}</p>
                    <h3 style="color:#FFF; margin:5px 0;">{val_waste_display}</h3>
                    <p style="color:#555; font-size:10px;">Potensi boros per tahun</p>
                </div>
                """, unsafe_allow_html=True)

            # 4. Download Report
            with k4:
                st.markdown("<br>", unsafe_allow_html=True)
                df_pd = df.to_pandas().sort_values(by="timestamp", ascending=False)
                csv = df_pd.to_csv(index=False).encode('utf-8')
                st.download_button(
                    label="📥 DOWNLOAD REPORT",
                    data=csv,
                    file_name='energy_audit.csv',
                    mime='text/csv',
                    key=f"dl_{unique_key}",
                    use_container_width=True
                )

    time.sleep(1)