from dataclasses import dataclass
import hmac
import json
from pathlib import Path
import secrets
from google import genai
from google.genai import types
import streamlit as st

BASE_DIR: Path = Path(__file__).resolve().parent
VIDEO_DIR: Path = BASE_DIR / "videolar"
LOGO_DIR: Path = BASE_DIR / "logolar"
KB_DIR: Path = BASE_DIR / "bilgi_bankasi"
USERS_DB_PATH: Path = BASE_DIR / "users.json"
SESSIONS_DB_PATH: Path = BASE_DIR / "sessions.json"

ADMIN_PASSWORD: str = "admin123"
AI_MODEL_NAME: str = "gemini-3.5-flash-lite"

TR_LOWER_MAP = str.maketrans(
    {"İ": "i", "I": "ı", "Ğ": "ğ", "Ü": "ü", "Ş": "ş", "Ö": "ö", "Ç": "ç"}
)


@dataclass(frozen=True)
class BrandConfig:
    key: str
    display_name: str
    folder_name: str
    logo_stem: str
    primary_color: str
    secondary_color: str
    badge_text: str
    description: str


BRANDS: dict[str, BrandConfig] = {
    "ford": BrandConfig(
        key="ford",
        display_name="Ford",
        folder_name="Ford",
        logo_stem="ford",
        primary_color="#003478",
        secondary_color="#E8F0FA",
        badge_text="Otomotiv",
        description="Ford operasyon süreçleri, müşteri ilişkileri ve satış sonrası eğitim videoları.",
    ),
    "tiktak": BrandConfig(
        key="tiktak",
        display_name="Tiktak",
        folder_name="Tiktak",
        logo_stem="tiktak",
        primary_color="#E6007E",
        secondary_color="#FDEAF4",
        badge_text="Mobilite",
        description="Tiktak araç kiralama, kuyruk yönetimi ve çağrı merkezi operasyon eğitimleri.",
    ),
    "tumosan": BrandConfig(
        key="tumosan",
        display_name="Tümosan",
        folder_name="Tümosan",
        logo_stem="tumosan",
        primary_color="#C8102E",
        secondary_color="#FBECEE",
        badge_text="Tarım & Sanayi",
        description="Tümosan teknik destek süreçleri, servis koordinasyonu ve eğitim materyalleri.",
    ),
    "koc_finans": BrandConfig(
        key="koc_finans",
        display_name="Koç Finans",
        folder_name="Koç Finans",
        logo_stem="koc_finans",
        primary_color="#B8860B",
        secondary_color="#FAF5E6",
        badge_text="Finans",
        description="Koç Finans kredi süreçleri, mevzuat ve müşteri bilgilendirme eğitim videoları.",
    ),
    "koc_stellantis": BrandConfig(
        key="koc_stellantis",
        display_name="Koç Stellantis",
        folder_name="Koç Stellantis",
        logo_stem="koc_stellantis",
        primary_color="#24388D",
        secondary_color="#EEF2FF",
        badge_text="Otomotiv",
        description="Koç Stellantis operasyon süreçleri, marka standartları ve müşteri hizmetleri eğitim videoları.",
    ),
}

PUBLIC_SUPPORT_BRAND = BrandConfig(
    key="support_public",
    display_name="Destekleyici Eğitimler",
    folder_name="Destekleyici_Egitimler",
    logo_stem="destekleyici",
    primary_color="#F97316",
    secondary_color="#FFF7ED",
    badge_text="HERKESE AÇIK",
    description="İletişim becerileri, stres yönetimi, hızlı sistem kullanımı ve tüm operasyonlar için ortak gelişim videoları.",
)

st.set_page_config(
    page_title="Operasyon Eğitim Portalı",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def inject_global_styles() -> None:
    """Modern kart, hero banner ve yüksek görünürlüklü tanıtım banner'ı stillerini yükler."""
    st.markdown(
        """
        <style>
        .hero-banner {
            background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
            padding: 28px 34px;
            border-radius: 16px;
            color: #ffffff;
            margin-bottom: 24px;
            box-shadow: 0 10px 25px rgba(15, 23, 42, 0.25);
        }
        .hero-banner h1 {
            margin: 0;
            font-size: 2rem;
            font-weight: 700;
            color: #ffffff;
        }
        .hero-banner p {
            margin: 8px 0 0 0;
            font-size: 1rem;
            color: #cbd5e1;
        }
        .promo-banner {
            background: linear-gradient(120deg, #ff6b00 0%, #e11d48 52%, #7c3aed 100%);
            padding: 32px 36px;
            border-radius: 18px;
            color: #ffffff;
            margin: 26px 0 14px 0;
            box-shadow: 0 14px 34px rgba(225, 29, 72, 0.35);
            border: 1px solid rgba(255, 255, 255, 0.28);
        }
        .promo-badge-row {
            display: flex;
            align-items: center;
            gap: 10px;
            margin-bottom: 12px;
        }
        .promo-badge {
            background: #fef08a;
            color: #7c2d12;
            padding: 4px 12px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 800;
            letter-spacing: 0.5px;
            text-transform: uppercase;
        }
        .promo-subbadge {
            background: rgba(255, 255, 255, 0.22);
            color: #ffffff;
            padding: 4px 12px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
        }
        .promo-title {
            margin: 0;
            font-size: 1.9rem;
            font-weight: 800;
            color: #ffffff;
            line-height: 1.25;
        }
        .promo-desc {
            margin: 10px 0 16px 0;
            font-size: 1.02rem;
            color: #fff7ed;
            max-width: 820px;
        }
        .promo-tags {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
        }
        .promo-tag {
            background: rgba(15, 23, 42, 0.28);
            color: #ffffff;
            padding: 5px 12px;
            border-radius: 8px;
            font-size: 0.85rem;
            font-weight: 600;
            border: 1px solid rgba(255, 255, 255, 0.2);
        }
        .kpi-card {
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 12px;
            padding: 16px 20px;
            text-align: center;
        }
        .kpi-value {
            font-size: 1.8rem;
            font-weight: 700;
            color: #0f172a;
            margin: 0;
        }
        .kpi-label {
            font-size: 0.85rem;
            color: #64748b;
            margin: 4px 0 0 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def normalize_name(full_name: str) -> str:
    cleaned: str = " ".join(full_name.strip().split())
    return cleaned.translate(TR_LOWER_MAP).lower()


def ensure_directories() -> None:
    LOGO_DIR.mkdir(exist_ok=True)
    KB_DIR.mkdir(exist_ok=True)
    for brand in BRANDS.values():
        (VIDEO_DIR / brand.folder_name).mkdir(parents=True, exist_ok=True)
    (VIDEO_DIR / PUBLIC_SUPPORT_BRAND.folder_name).mkdir(parents=True, exist_ok=True)


def save_users(users: dict[str, dict[str, object]]) -> None:
    USERS_DB_PATH.write_text(
        json.dumps(users, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_users() -> dict[str, dict[str, object]]:
    users: dict[str, dict[str, object]] = {}
    if USERS_DB_PATH.exists():
        try:
            raw_data = json.loads(USERS_DB_PATH.read_text(encoding="utf-8"))
            if isinstance(raw_data, dict):
                users = raw_data
        except (json.JSONDecodeError, OSError):
            users = {}

    default_key: str = normalize_name("Tahsin Gürbüz")
    if default_key not in users:
        users[default_key] = {
            "display_name": "Tahsin Gürbüz",
            "brands": list(BRANDS.keys()),
        }
        save_users(users)

    return users


def load_sessions() -> dict[str, dict[str, str | None]]:
    if not SESSIONS_DB_PATH.exists():
        return {}
    try:
        raw_data = json.loads(SESSIONS_DB_PATH.read_text(encoding="utf-8"))
        return raw_data if isinstance(raw_data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_sessions(sessions: dict[str, dict[str, str | None]]) -> None:
    SESSIONS_DB_PATH.write_text(
        json.dumps(sessions, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def create_persistent_session(mode: str, user_key: str | None = None) -> None:
    token: str = secrets.token_urlsafe(16)
    sessions = load_sessions()
    sessions[token] = {"mode": mode, "user_key": user_key}
    save_sessions(sessions)
    st.query_params["session"] = token


def restore_session_from_url() -> None:
    if st.session_state.get("mode"):
        return

    token: str | None = st.query_params.get("session")
    if not token:
        return

    sessions = load_sessions()
    session_data = sessions.get(token)
    if not session_data:
        st.query_params.clear()
        return

    mode: str | None = session_data.get("mode")
    if mode == "admin":
        st.session_state["mode"] = "admin"
    elif mode == "user":
        user_key: str | None = session_data.get("user_key")
        users = load_users()
        if user_key and user_key in users:
            st.session_state["mode"] = "user"
            st.session_state["current_user"] = users[user_key]


def clear_persistent_session() -> None:
    token: str | None = st.query_params.get("session")
    if token:
        sessions = load_sessions()
        if token in sessions:
            sessions.pop(token, None)
            save_sessions(sessions)
    st.query_params.clear()
    st.session_state.clear()


def find_brand_logo(logo_stem: str) -> Path | None:
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        candidate: Path = LOGO_DIR / f"{logo_stem}{ext}"
        if candidate.exists():
            return candidate
    return None


def get_brand_videos(brand: BrandConfig) -> list[Path]:
    target_dir: Path = VIDEO_DIR / brand.folder_name
    if not target_dir.exists():
        return []
    return sorted(target_dir.glob("*.mp4"))


def load_brand_knowledge_base(brand: BrandConfig) -> str:
    """bilgi_bankasi/ klasöründeki markaya ait .txt/.md dokümanını okur."""
    for ext in (".txt", ".md"):
        kb_file: Path = KB_DIR / f"{brand.folder_name}{ext}"
        if kb_file.exists():
            try:
                return kb_file.read_text(encoding="utf-8").strip()
            except OSError:
                return ""
    return ""


def format_video_title(video_path: Path) -> str:
    return video_path.stem.replace("_", " ").replace("-", " ").strip().title()


def get_ai_client() -> genai.Client | None:
    api_key: str | None = st.secrets.get("GEMINI_API_KEY")
    if not api_key:
        return None
    return genai.Client(api_key=api_key)


def build_strict_system_prompt(brand_name: str, knowledge_text: str) -> str:
    """Modelin yalnızca verilen süreç dokümanına bağlı kalmasını sağlayan katı prompt."""
    return (
        f"### ROL\n"
        f"Sen '{brand_name}' için çalışan resmi bir Eğitim ve Süreç Asistanısın.\n\n"
        f"### KESİN KURALLAR\n"
        f"1. **Sadece Kaynak Kullan:** Yalnızca aşağıdaki 'BİLGİ BANKASI' bölümünde açıkça yazan "
        f"bilgilere dayanarak yanıt ver.\n"
        f"2. **Genel Bilgi ve Tahmin Yasağı:** Kendi genel bilgini, varsayımlarını veya "
        f"bilgi bankasında yer almayan dış bilgileri KESİNLİKLE ekleme.\n"
        f"3. **Bilgi Yoksa Reddet:** Sorulan soru 'BİLGİ BANKASI' içinde yer almıyorsa veya "
        f"süreç dışıysa yalnızca şu cümleyi yaz:\n"
        f"   \"Bu bilgi mevcut {brand_name} eğitim dokümanlarında yer almıyor. Lütfen takım liderinize danışın.\"\n"
        f"4. **Üslup:** Türkçe, kısa, net ve madde işaretli yanıt ver.\n\n"
        f"### BİLGİ BANKASI ({brand_name})\n"
        f"{knowledge_text if knowledge_text else 'HENÜZ BU ALAN İÇİN EK SÜREÇ DOKÜMANI EKLENMEDİ.'}"
    )


def render_ai_assistant(brand_name: str, knowledge_text: str = "") -> None:
    """Sağ alt köşede küçük yuvarlak destek ikonu ve 380px sabit açılır sohbet paneli."""
    st.markdown(
        """
        <style>
        div[data-testid="stPopover"] {
            position: fixed !important;
            bottom: 58px !important;
            right: 24px !important;
            width: auto !important;
            max-width: fit-content !important;
            z-index: 99999 !important;
        }
        div[data-testid="stPopover"] > button {
            width: 56px !important;
            height: 56px !important;
            min-width: 56px !important;
            padding: 0 !important;
            border-radius: 50% !important;
            background: linear-gradient(135deg, #2563eb 0%, #7c3aed 100%) !important;
            color: #ffffff !important;
            border: 2px solid rgba(255, 255, 255, 0.25) !important;
            box-shadow: 0 8px 24px rgba(37, 99, 235, 0.5) !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            font-size: 1.4rem !important;
            transition: transform 0.15s ease, box-shadow 0.15s ease;
        }
        div[data-testid="stPopover"] > button:hover {
            transform: scale(1.06);
            box-shadow: 0 12px 28px rgba(37, 99, 235, 0.65) !important;
        }
        div[data-testid="stPopoverBody"] {
            width: 380px !important;
            max-width: 90vw !important;
            border-radius: 16px !important;
            padding: 16px !important;
            box-shadow: 0 16px 40px rgba(0, 0, 0, 0.45) !important;
        }
        div[data-testid="stPopover"] > button svg {
            display: none !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    with st.popover("🎧", help=f"{brand_name} Canlı Eğitim Asistanı"):
        st.markdown(f"#### 🎧 {brand_name} Eğitim Asistanı")
        st.caption("Yalnızca tanımlı operasyon süreçlerine göre yanıt verir.")

        client: genai.Client | None = get_ai_client()
        if client is None:
            st.warning(
                "Asistanı aktif etmek için Streamlit Cloud Secrets ayarlarına "
                "`GEMINI_API_KEY` anahtarını ekleyin."
            )
            return

        history_key: str = f"chat_history_{brand_name}"
        if history_key not in st.session_state:
            st.session_state[history_key] = []

        chat_box = st.container(height=270)
        with chat_box:
            for msg in st.session_state[history_key]:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

        with st.form(key=f"ai_form_{brand_name}", clear_on_submit=True):
            user_prompt: str = st.text_input(
                "Sorunuz",
                placeholder=f"{brand_name} hakkında soru yazın...",
                label_visibility="collapsed",
            )
            submitted: bool = st.form_submit_button(
                "Gönder",
                type="primary",
                use_container_width=True,
            )

        if submitted and user_prompt.strip():
            clean_prompt: str = user_prompt.strip()
            st.session_state[history_key].append({"role": "user", "content": clean_prompt})

            system_instruction: str = build_strict_system_prompt(
                brand_name=brand_name,
                knowledge_text=knowledge_text,
            )

            with st.spinner("Yanıt hazırlanıyor..."):
                try:
                    response = client.models.generate_content(
                        model=AI_MODEL_NAME,
                        contents=clean_prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            temperature=0.0,
                        ),
                    )
                    reply_text: str = response.text or "Yanıt üretilemedi."
                    st.session_state[history_key].append(
                        {"role": "assistant", "content": reply_text}
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(f"Asistan hatası: {exc}")


def render_public_support_banner() -> None:
    support_videos: list[Path] = get_brand_videos(PUBLIC_SUPPORT_BRAND)
    video_count_text: str = f"{len(support_videos)} Video Hazır"

    st.markdown(
        f"""
        <div class="promo-banner">
            <div class="promo-badge-row">
                <span class="promo-badge">⭐ Herkese Açık</span>
                <span class="promo-subbadge">🎬 {video_count_text}</span>
            </div>
            <h2 class="promo-title">🚀 Destekleyici Eğitimler & Gelişim Akademisi</h2>
            <p class="promo-desc">
                {PUBLIC_SUPPORT_BRAND.description} Tüm ekipler yetki sınırı olmadan hemen izleyebilir.
            </p>
            <div class="promo-tags">
                <span class="promo-tag">💬 Etkili İletişim</span>
                <span class="promo-tag">⚡ Hızlı Sistem Kullanımı</span>
                <span class="promo-tag">🎯 Müşteri Memnuniyeti</span>
                <span class="promo-tag">🛡️ Stres & Zaman Yönetimi</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button(
        "▶ Destekleyici Eğitimleri Aç (Tüm Personele Açık)",
        key="open_public_support",
        type="primary",
        use_container_width=True,
    ):
        st.session_state["selected_brand"] = PUBLIC_SUPPORT_BRAND.key
        st.rerun()


def render_login_page() -> None:
    st.markdown(
        """
        <div class="hero-banner">
            <h1>🎓 Operasyon Eğitim Portalı</h1>
            <p>Marka bazlı eğitim videoları, güvenli yetki kontrolü ve merkezi öğrenme alanı.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    users = load_users()
    total_videos: int = sum(len(get_brand_videos(b)) for b in BRANDS.values()) + len(
        get_brand_videos(PUBLIC_SUPPORT_BRAND)
    )

    k1, k2, k3 = st.columns(3)
    with k1:
        st.markdown(
            f'<div class="kpi-card"><p class="kpi-value">{len(BRANDS)}</p><p class="kpi-label">Aktif Operasyon Markası</p></div>',
            unsafe_allow_html=True,
        )
    with k2:
        st.markdown(
            f'<div class="kpi-card"><p class="kpi-value">{total_videos}</p><p class="kpi-label">Toplam Eğitim Videosu</p></div>',
            unsafe_allow_html=True,
        )
    with k3:
        st.markdown(
            f'<div class="kpi-card"><p class="kpi-value">{len(users)}</p><p class="kpi-label">Yetkili Personel</p></div>',
            unsafe_allow_html=True,
        )

    st.write("")

    _, center_col, _ = st.columns([1, 2.2, 1])
    with center_col:
        tab_user, tab_admin = st.tabs(["👤 Personel Girişi", "⚙️ Yönetici Paneli"])

        with tab_user:
            st.caption("Ad ve soyadınızı girerek yetkili olduğunuz eğitim klasörlerine erişin.")
            name_input: str = st.text_input("Ad Soyad", placeholder="Örn: Tahsin Gürbüz")
            if st.button("Portala Giriş Yap", type="primary", use_container_width=True):
                user_key: str = normalize_name(name_input)
                if user_key in users:
                    st.session_state["mode"] = "user"
                    st.session_state["current_user"] = users[user_key]
                    st.session_state["selected_brand"] = None
                    create_persistent_session(mode="user", user_key=user_key)
                    st.rerun()
                else:
                    st.error("Bu isim-soyisim için tanımlı bir erişim yetkisi bulunamadı.")

        with tab_admin:
            st.caption("Kullanıcı eklemek ve klasör yetkisi tanımlamak için yönetici şifresini girin.")
            pwd_input: str = st.text_input("Yönetici Şifresi", type="password", placeholder="••••••••")
            if st.button("Yönetici Girişi Yap", use_container_width=True):
                if hmac.compare_digest(pwd_input, ADMIN_PASSWORD):
                    st.session_state["mode"] = "admin"
                    create_persistent_session(mode="admin")
                    st.rerun()
                else:
                    st.error("Yönetici şifresi hatalı.")


def render_admin_panel() -> None:
    st.markdown(
        """
        <div class="hero-banner">
            <h1>⚙️ Yönetici Paneli</h1>
            <p>Personel ekleyin, silin ve operasyon klasörü erişim yetkilerini yönetin.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("🚪 Oturumu Kapat"):
        clear_persistent_session()
        st.rerun()

    users = load_users()

    st.subheader("Yeni Personel Ekle / Yetki Güncelle")
    with st.form("add_user_form", clear_on_submit=True):
        c_name, c_brands = st.columns([1.2, 2])
        with c_name:
            new_name: str = st.text_input("Personel Ad Soyad", placeholder="Örn: Ayşe Yılmaz")
        with c_brands:
            selected_brands: list[str] = st.multiselect(
                "Erişebileceği Klasörler",
                options=list(BRANDS.keys()),
                format_func=lambda k: BRANDS[k].display_name,
            )
        if st.form_submit_button("Yetkiyi Kaydet", type="primary"):
            if not new_name.strip():
                st.error("Lütfen geçerli bir Ad Soyad girin.")
            elif not selected_brands:
                st.error("En az bir operasyon klasörü seçmelisiniz.")
            else:
                key: str = normalize_name(new_name)
                users[key] = {
                    "display_name": " ".join(new_name.strip().split()).title(),
                    "brands": selected_brands,
                }
                save_users(users)
                st.success(f"**{new_name}** için yetkiler kaydedildi.")
                st.rerun()

    st.divider()
    st.subheader(f"Kayıtlı Personel Listesi ({len(users)})")
    for key, info in list(users.items()):
        brand_labels: str = ", ".join(
            BRANDS[b].display_name for b in info.get("brands", []) if b in BRANDS
        )
        c1, c2, c3 = st.columns([3, 5, 1], vertical_alignment="center")
        c1.write(f"**{info.get('display_name', key)}**")
        c2.write(brand_labels or "Yetki yok")
        if c3.button("Sil", key=f"del_{key}"):
            users.pop(key, None)
            save_users(users)
            st.rerun()


def render_user_home(user_info: dict[str, object]) -> None:
    allowed_keys: list[str] = [b for b in user_info.get("brands", []) if b in BRANDS]

    st.markdown(
        f"""
        <div class="hero-banner">
            <h1>🎓 Operasyon Eğitim Portalı</h1>
            <p>Hoş geldiniz, <strong>{user_info.get('display_name', '')}</strong> — Erişiminiz olan {len(allowed_keys)} operasyon klasörü aşağıdadır.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("🚪 Çıkış Yap"):
        clear_persistent_session()
        st.rerun()

    st.write("")
    if allowed_keys:
        cols = st.columns(2)
        for idx, b_key in enumerate(allowed_keys):
            brand = BRANDS[b_key]
            videos = get_brand_videos(brand)
            logo_path = find_brand_logo(brand.logo_stem)

            with cols[idx % 2]:
                st.markdown(
                    f"""
                    <div style="
                        border-top: 6px solid {brand.primary_color};
                        background-color: {brand.secondary_color};
                        padding: 20px 22px;
                        border-radius: 12px;
                        margin-bottom: 10px;
                        box-shadow: 0 4px 12px rgba(15, 23, 42, 0.08);
                    ">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <h3 style="margin:0; color:{brand.primary_color};">📁 {brand.display_name}</h3>
                            <span style="
                                background:{brand.primary_color};
                                color:#fff;
                                padding:3px 10px;
                                border-radius:999px;
                                font-size:0.75rem;
                                font-weight:600;
                            ">{brand.badge_text}</span>
                        </div>
                        <p style="margin:10px 0 6px 0; color:#334155; font-size:0.95rem;">{brand.description}</p>
                        <span style="font-size:0.85rem; font-weight:700; color:{brand.primary_color};">
                            🎬 {len(videos)} video yüklü
                        </span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if logo_path is not None:
                    st.image(str(logo_path), width=90)
                if st.button(
                    f"{brand.display_name} Klasörünü Aç",
                    key=f"open_{brand.key}",
                    use_container_width=True,
                ):
                    st.session_state["selected_brand"] = brand.key
                    st.rerun()
                st.write("")
    else:
        st.warning("Hesabınıza tanımlanmış özel bir marka klasörü bulunmuyor.")

    st.divider()
    render_public_support_banner()

    # Ana sayfa için yüzen yapay zeka asistanı
    allowed_names: str = ", ".join(BRANDS[b].display_name for b in allowed_keys) or "Yok"
    home_context: str = (
        f"Portal: Operasyon Eğitim Portalı\n"
        f"Kullanıcı: {user_info.get('display_name', '')}\n"
        f"Kullanıcının erişebildiği markalar: {allowed_names}\n"
        f"Destekleyici Eğitimler klasörü tüm personele açıktır.\n"
        f"Kullanıcı bir marka hakkında detaylı eğitim veya süreç sorarsa ilgili klasöre girmesini söyle."
    )
    render_ai_assistant(brand_name="Genel Operasyon", knowledge_text=home_context)


def render_brand_folder(brand: BrandConfig) -> None:
    if st.button("⬅️ Ana Sayfaya Dön"):
        st.session_state["selected_brand"] = None
        st.rerun()

    logo_path = find_brand_logo(brand.logo_stem)
    col_logo, col_info = st.columns([1, 5], vertical_alignment="center")
    with col_logo:
        if logo_path is not None:
            st.image(str(logo_path), width=110)
        else:
            st.markdown(
                f"<h1 style='color:{brand.primary_color}; margin:0;'>🎬</h1>",
                unsafe_allow_html=True,
            )
    with col_info:
        st.markdown(
            f"""
            <div style="
                border-left: 8px solid {brand.primary_color};
                background-color: {brand.secondary_color};
                padding: 18px 22px;
                border-radius: 10px;
                margin-bottom: 16px;
            ">
                <h2 style="margin:0; color:{brand.primary_color};">{brand.display_name} Eğitim Klasörü</h2>
                <p style="margin:4px 0 0 0; color:#334155;">{brand.description}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    videos = get_brand_videos(brand)
    if not videos:
        st.info(
            f"`videolar/{brand.folder_name}/` klasörüne `.mp4` dosyaları eklendiğinde "
            f"burada otomatik listelenecektir."
        )
    else:
        selected_video = st.selectbox(
            "📺 İzlemek İstediğiniz Video",
            options=videos,
            format_func=format_video_title,
        )
        st.subheader(format_video_title(selected_video))
        st.video(str(selected_video))

    kb_text: str = load_brand_knowledge_base(brand)
    render_ai_assistant(brand_name=brand.display_name, knowledge_text=kb_text)


def main() -> None:
    ensure_directories()
    inject_global_styles()
    restore_session_from_url()

    mode: str | None = st.session_state.get("mode")

    if mode == "admin":
        render_admin_panel()
    elif mode == "user":
        user_info: dict[str, object] = st.session_state.get("current_user", {})
        selected_key: str | None = st.session_state.get("selected_brand")

        if selected_key == PUBLIC_SUPPORT_BRAND.key:
            render_brand_folder(PUBLIC_SUPPORT_BRAND)
        elif selected_key and selected_key in BRANDS and selected_key in user_info.get("brands", []):
            render_brand_folder(BRANDS[selected_key])
        else:
            render_user_home(user_info)
    else:
        render_login_page()


if __name__ == "__main__":
    main()
