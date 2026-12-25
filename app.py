import json
import uuid
from pathlib import Path
from typing import Any

import streamlit as st
from google import genai
from google.genai import types

# --- Sayfa Yapılandırması ---
st.set_page_config(
    page_title="Operasyon Eğitim Portalı",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- Sabit Yollar ve Yapılandırma ---
BASE_DIR: Path = Path(__file__).parent
USERS_FILE: Path = BASE_DIR / "users.json"
SESSIONS_FILE: Path = BASE_DIR / "sessions.json"
LOGOS_DIR: Path = BASE_DIR / "logolar"
VIDEOS_DIR: Path = BASE_DIR / "videolar"
KB_DIR: Path = BASE_DIR / "bilgi_bankasi"

BRANDS: dict[str, dict[str, str]] = {
    "Ford": {
        "logo": "ford.png",
        "desc": "Ford operasyon süreçleri ve müşteri hizmetleri eğitim videoları.",
    },
    "Tiktak": {
        "logo": "tiktak.png",
        "desc": "Tiktak süreçleri ve çağrı yönetimi eğitim içerikleri.",
    },
    "Tümosan": {
        "logo": "tumosan.png",
        "desc": "Tümosan destek ve operasyon eğitim videoları.",
    },
    "Koç Finans": {
        "logo": "koc_finans.png",
        "desc": "Koç Finans kredi, ödeme ve operasyon eğitimleri.",
    },
    "Koç Stellantis": {
        "logo": "koc_stellantis.png",
        "desc": "Koç Stellantis operasyon süreçleri, marka standartları ve müşteri hizmetleri eğitim videoları.",
    },
    "Destekleyici Eğitimler": {
        "logo": "destekleyici.png",
        "desc": "Genel yetkinlik ve destekleyici eğitim videoları.",
    },
}


# --- Yardımcı Fonksiyonlar ---
def load_json(path: Path, default: Any) -> Any:
    """JSON dosyasını güvenli şekilde okur; yoksa varsayılan değeri döndürür."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def save_json(path: Path, data: Any) -> None:
    """Veriyi UTF-8 formatında JSON dosyasına kaydeder."""
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_users() -> list[str]:
    """users.json dosyasını dict veya list olsa da temiz bir list[str] olarak döndürür."""
    raw_data: Any = load_json(USERS_FILE, [])
    if isinstance(raw_data, dict):
        return list(raw_data.keys())
    if isinstance(raw_data, list):
        return [str(u) for u in raw_data]
    return []


def add_user(new_user: str) -> bool:
    """Yeni kullanıcıyı mevcut JSON formatını (dict/list) bozmadan ekler."""
    raw_data: Any = load_json(USERS_FILE, {})
    key: str = new_user.strip()
    if not key:
        return False

    if isinstance(raw_data, dict):
        if key.lower() in {k.lower() for k in raw_data}:
            return False
        raw_data[key] = {"role": "user"}
        save_json(USERS_FILE, raw_data)
        return True

    if isinstance(raw_data, list):
        if key.lower() in {str(u).lower() for u in raw_data}:
            return False
        raw_data.append(key)
        save_json(USERS_FILE, raw_data)
        return True

    return False


def extract_display_name(raw_user: Any) -> str:
    """Oturum verisi dict veya str olsa da temiz kullanıcı adını döndürür."""
    if isinstance(raw_user, dict):
        return str(raw_user.get("user_key") or raw_user.get("name") or "Kullanıcı").title()
    return str(raw_user).title()


def format_video_title(file_name: str) -> str:
    """Dosya adını temiz ve okunabilir bir başlığa dönüştürür."""
    return Path(file_name).stem.replace("_", " ").replace("  ", " ").strip()


def load_knowledge_base() -> str:
    """bilgi_bankasi klasöründeki tüm metin dosyalarını birleştirir."""
    if not KB_DIR.exists():
        return ""
    texts: list[str] = []
    for file_path in sorted(KB_DIR.rglob("*")):
        if file_path.suffix.lower() in {".txt", ".md"}:
            try:
                content: str = file_path.read_text(encoding="utf-8").strip()
                if content:
                    texts.append(f"### Kaynak: {file_path.name}\n{content}")
            except OSError:
                continue
    return "\n\n".join(texts)


def ask_gemini_assistant(user_question: str, kb_content: str) -> str:
    """Sadece bilgi bankası dokümanlarına bağlı kalarak Gemini yanıtı üretir."""
    api_key: str | None = st.secrets.get("GEMINI_API_KEY")
    if not api_key:
        return "GEMINI_API_KEY gizli anahtarı tanımlı değil."
    if not kb_content:
        return "Bilgi bankasında tanımlı doküman bulunamadı."

    system_instruction: str = (
        "Sen bir operasyon eğitim asistanısın. "
        "Yalnızca aşağıda verilen BİLGİ BANKASI içeriğine dayanarak yanıt ver. "
        "Dokümanlarda olmayan hiçbir bilgiyi tahmin etme veya uydurma. "
        "Cevap dokümanda yoksa açıkça 'Bu bilgi eğitim dokümanlarında yer almıyor.' de.\n\n"
        f"BİLGİ BANKASI:\n{kb_content}"
    )

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=user_question,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.0,
            ),
        )
        return response.text or "Yanıt üretilemedi."
    except Exception as exc:
        return f"Asistan yanıt verirken hata oluştu: {exc}"


# --- Oturum Yönetimi ---
def init_session() -> None:
    """URL query parametresinden oturumu geri yükler ve state değişkenlerini hazırlar."""
    defaults: dict[str, Any] = {
        "authenticated": False,
        "user_name": "",
        "selected_brand": next(iter(BRANDS)),
        "selected_video_path": None,
        "chat_history": [],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

    if not st.session_state["authenticated"]:
        token: str | None = st.query_params.get("session")
        if token:
            sessions: dict[str, Any] = load_json(SESSIONS_FILE, {})
            if token in sessions:
                st.session_state["authenticated"] = True
                st.session_state["user_name"] = extract_display_name(sessions[token])


def login_user(name: str) -> None:
    """Kullanıcıyı doğrular ve kalıcı oturum anahtarı oluşturur."""
    token: str = str(uuid.uuid4())
    sessions: dict[str, Any] = load_json(SESSIONS_FILE, {})
    sessions[token] = name
    save_json(SESSIONS_FILE, sessions)

    st.session_state["authenticated"] = True
    st.session_state["user_name"] = extract_display_name(name)
    st.query_params["session"] = token


def logout_user() -> None:
    """Oturumu kapatır ve query parametresini temizler."""
    token: str | None = st.query_params.get("session")
    if token:
        sessions: dict[str, Any] = load_json(SESSIONS_FILE, {})
        sessions.pop(token, None)
        save_json(SESSIONS_FILE, sessions)
    st.query_params.clear()
    st.session_state["authenticated"] = False
    st.session_state["user_name"] = ""
    st.session_state["selected_video_path"] = None


# --- Arayüz Bileşenleri ---
def render_floating_assistant() -> None:
    """Sağ alt köşede sabit duran Gemini destek popover widget'ını çizer."""
    st.markdown(
        """
        <style>
        div[data-testid="stPopover"] {
            position: fixed;
            bottom: 24px;
            right: 24px;
            z-index: 9999;
        }
        div[data-testid="stPopover"] > button {
            border-radius: 50%;
            width: 56px;
            height: 56px;
            font-size: 24px;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.25);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    with st.popover("🎧", use_container_width=False):
        st.markdown("### Eğitim Destek Asistanı")
        st.caption("Yanıtlar yalnızca bilgi bankası dokümanlarıyla sınırlıdır.")

        chat_container = st.container(height=280)
        with chat_container:
            for msg in st.session_state["chat_history"]:
                with st.chat_message(msg["role"]):
                    st.write(msg["content"])

        prompt: str | None = st.chat_input("Sorunuzu yazın...", key="floating_ai_input")
        if prompt:
            st.session_state["chat_history"].append({"role": "user", "content": prompt})
            kb_content: str = load_knowledge_base()
            reply: str = ask_gemini_assistant(prompt, kb_content)
            st.session_state["chat_history"].append({"role": "assistant", "content": reply})
            st.rerun()


def render_login_screen() -> None:
    """İsim tabanlı giriş ekranını ve yönetici paneli erişimini gösterir."""
    _, center, _ = st.columns([1, 2, 1])
    with center:
        st.title("🎓 Operasyon Eğitim Portalı")
        st.write("Devam etmek için kayıtlı adınızı ve soyadınızı girin.")

        user_input: str = st.text_input("Ad Soyad").strip()
        if st.button("Giriş Yap", type="primary", use_container_width=True):
            users: list[str] = load_users()
            matched: str | None = next(
                (u for u in users if u.lower() == user_input.lower()),
                None,
            )
            if matched:
                login_user(matched)
                st.rerun()
            else:
                st.error("Kullanıcı bulunamadı. Lütfen yöneticinizle iletişime geçin.")

        with st.expander("Yönetici Paneli"):
            admin_pass: str = st.text_input("Yönetici Şifresi", type="password")
            if admin_pass == "admin123":
                new_user: str = st.text_input("Yeni Kullanıcı Ekle (Ad Soyad)").strip()
                if st.button("Ekle"):
                    if add_user(new_user):
                        st.success(f"{new_user} eklendi.")
                        st.rerun()
                    else:
                        st.warning("Kullanıcı zaten kayıtlı veya geçersiz isim.")
                st.write("Kayıtlı Kullanıcılar:", load_users())


def render_sidebar() -> None:
    """Sol yan menüde markaları sadece logo ve isim olarak kategori halinde listeler."""
    with st.sidebar:
        st.markdown("### 🎓 Operasyon Eğitimleri")
        st.caption(f"👤 {extract_display_name(st.session_state['user_name'])}")
        st.divider()
        st.markdown("**Marka Kategorileri**")

        for brand_name, info in BRANDS.items():
            is_active: bool = st.session_state["selected_brand"] == brand_name
            logo_path: Path = LOGOS_DIR / info["logo"]

            logo_col, btn_col = st.columns([1, 3.6], vertical_alignment="center")
            with logo_col:
                if logo_path.exists():
                    st.image(str(logo_path), width=32)
                else:
                    st.markdown("📁")
            with btn_col:
                if st.button(
                    brand_name,
                    key=f"sidebar_brand_{brand_name}",
                    type="primary" if is_active else "secondary",
                    use_container_width=True,
                ):
                    st.session_state["selected_brand"] = brand_name
                    st.session_state["selected_video_path"] = None
                    st.rerun()

        st.divider()
        if st.button("Çıkış Yap", use_container_width=True):
            logout_user()
            st.rerun()


def render_brand_content(brand_name: str) -> None:
    """Sağ ana alanda seçili markanın videolarını kartlar halinde gösterir."""
    video_dir: Path = VIDEOS_DIR / brand_name
    mp4_files: list[Path] = sorted(video_dir.glob("*.mp4")) if video_dir.exists() else []

    # 1. DURUM: Bir video seçildiyse -> Sadece oynatma sayfasını göster
    if st.session_state["selected_video_path"] is not None:
        selected_path: Path = Path(st.session_state["selected_video_path"])

        if st.button("← Video Listesine Dön"):
            st.session_state["selected_video_path"] = None
            st.rerun()

        st.divider()
        st.subheader(format_video_title(selected_path.name))

        _, center_col, _ = st.columns([1, 4, 1])
        with center_col:
            if selected_path.exists():
                st.video(str(selected_path))
            else:
                st.error("Video dosyası bulunamadı.")
        return

    # 2. DURUM: Video seçilmediyse -> 3 sütunlu kart ızgarası
    st.title(f"{brand_name}")
    st.caption(BRANDS[brand_name]["desc"])
    st.divider()

    if not mp4_files:
        st.info(f"{brand_name} klasöründe henüz eğitim videosu bulunmuyor.")
        return

    st.caption(f"Toplam **{len(mp4_files)}** eğitim videosu listeleniyor.")
    cols = st.columns(3)

    for idx, video_path in enumerate(mp4_files):
        title: str = format_video_title(video_path.name)
        size_mb: float = video_path.stat().st_size / (1024 * 1024)

        with cols[idx % 3]:
            with st.container(border=True):
                st.markdown(f"**🎬 {title}**")
                st.caption(f"Boyut: {size_mb:.1f} MB")
                if st.button(
                    "Videoyu İzle",
                    key=f"play_{brand_name}_{idx}",
                    type="primary",
                    use_container_width=True,
                ):
                    st.session_state["selected_video_path"] = str(video_path)
                    st.rerun()


# --- Ana Akış ---
def main() -> None:
    """Uygulama giriş noktası."""
    init_session()

    if not st.session_state["authenticated"]:
        render_login_screen()
        return

    render_sidebar()
    render_brand_content(st.session_state["selected_brand"])
    render_floating_assistant()


if __name__ == "__main__":
    main()
