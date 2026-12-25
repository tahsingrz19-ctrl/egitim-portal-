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


def normalize_users_dict(raw_data: Any) -> dict[str, dict[str, Any]]:
    """users.json dosyası eski list veya dict formatında olsa da standart dict'e çevirir."""
    all_brands: list[str] = list(BRANDS.keys())
    normalized: dict[str, dict[str, Any]] = {}

    if isinstance(raw_data, list):
        for item in raw_data:
            name: str = str(item).strip()
            if name:
                normalized[name] = {"role": "user", "brands": all_brands}
    elif isinstance(raw_data, dict):
        for key, value in raw_data.items():
            name = str(key).strip()
            if not name:
                continue
            if isinstance(value, dict):
                brands: list[str] = value.get("brands", all_brands)
                role: str = str(value.get("role", "user"))
                normalized[name] = {"role": role, "brands": [b for b in brands if b in BRANDS]}
            else:
                normalized[name] = {"role": "user", "brands": all_brands}
    return normalized


def load_users_db() -> dict[str, dict[str, Any]]:
    """Kullanıcı veritabanını normalize edilmiş sözlük olarak döndürür."""
    return normalize_users_dict(load_json(USERS_FILE, {}))


def save_user_entry(name: str, brands: list[str], role: str = "user") -> None:
    """Kullanıcıyı ekler veya mevcut marka yetkilerini günceller."""
    db: dict[str, dict[str, Any]] = load_users_db()
    clean_name: str = name.strip()
    if not clean_name:
        return
    db[clean_name] = {"role": role, "brands": brands}
    save_json(USERS_FILE, db)


def delete_user_entry(name: str) -> None:
    """Belirtilen kullanıcıyı veritabanından siler."""
    db: dict[str, dict[str, Any]] = load_users_db()
    if name in db:
        db.pop(name)
        save_json(USERS_FILE, db)


def get_allowed_brands(user_name: str) -> list[str]:
    """Kullanıcının erişim yetkisi olan markaları döndürür."""
    db: dict[str, dict[str, Any]] = load_users_db()
    matched_key: str | None = next(
        (k for k in db if k.lower() == user_name.lower()),
        None,
    )
    if matched_key is None:
        return list(BRANDS.keys())
    return db[matched_key].get("brands", list(BRANDS.keys()))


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

    allowed: list[str] = get_allowed_brands(name)
    st.session_state["authenticated"] = True
    st.session_state["user_name"] = extract_display_name(name)
    st.session_state["selected_brand"] = allowed[0] if allowed else None
    st.session_state["selected_video_path"] = None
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
def render_admin_panel() -> None:
    """Kullanıcı ekleme, marka yetkilendirme ve silme işlemlerini görsel kartlarla sunar."""
    users_db: dict[str, dict[str, Any]] = load_users_db()
    all_brand_names: list[str] = list(BRANDS.keys())

    # Üst Özet Kartları
    stat1, stat2 = st.columns(2)
    stat1.metric("Toplam Kullanıcı", len(users_db))
    stat2.metric("Aktif Marka Sayısı", len(all_brand_names))

    tab_add, tab_manage = st.tabs(["➕ Yeni Kullanıcı Ekle", "📋 Kayıtlı Kullanıcılar & Yetkiler"])

    # Sekme 1: Yeni Kullanıcı Ekleme ve Marka Seçimi
    with tab_add:
        with st.container(border=True):
            new_name: str = st.text_input(
                "Ad Soyad",
                placeholder="Örn: Ozan Telli",
                key="admin_new_user_name",
            ).strip()

            selected_brands: list[str] = st.multiselect(
                "Erişebileceği Markalar",
                options=all_brand_names,
                default=all_brand_names,
                key="admin_new_user_brands",
            )

            if st.button("Kullanıcıyı Kaydet", type="primary", use_container_width=True):
                if not new_name:
                    st.warning("Lütfen geçerli bir Ad Soyad girin.")
                elif not selected_brands:
                    st.warning("Lütfen en az bir marka seçin.")
                elif new_name.lower() in {k.lower() for k in users_db}:
                    st.error(f"'{new_name}' zaten kayıtlı. Yetkisini yan sekmeden güncelleyebilirsiniz.")
                else:
                    save_user_entry(new_name, selected_brands)
                    st.success(f"'{new_name}' başarıyla eklendi ({len(selected_brands)} marka).")
                    st.rerun()

    # Sekme 2: Kayıtlı Kullanıcı Kartları, Yetki Güncelleme ve Silme
    with tab_manage:
        if not users_db:
            st.info("Henüz kayıtlı kullanıcı bulunmuyor.")
            return

        for idx, (u_name, u_data) in enumerate(sorted(users_db.items())):
            current_brands: list[str] = u_data.get("brands", all_brand_names)

            with st.container(border=True):
                header_col, del_col = st.columns([4, 1], vertical_alignment="center")
                with header_col:
                    st.markdown(f"**👤 {u_name.title()}**")
                    st.caption(f"Yetkili Marka: {len(current_brands)} / {len(all_brand_names)}")
                with del_col:
                    if st.button("🗑️ Sil", key=f"del_user_{idx}", use_container_width=True):
                        delete_user_entry(u_name)
                        st.rerun()

                updated_brands: list[str] = st.multiselect(
                    "Marka Yetkileri",
                    options=all_brand_names,
                    default=[b for b in current_brands if b in all_brand_names],
                    key=f"edit_brands_{idx}",
                    label_visibility="collapsed",
                )

                if set(updated_brands) != set(current_brands):
                    if st.button("💾 Yetkileri Güncelle", key=f"save_brands_{idx}", type="primary"):
                        save_user_entry(u_name, updated_brands)
                        st.success(f"'{u_name.title()}' yetkileri güncellendi.")
                        st.rerun()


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
    """İsim tabanlı giriş ekranını ve görsel yönetici panelini gösterir."""
    _, center, _ = st.columns([1, 2.2, 1])
    with center:
        st.title("🎓 Operasyon Eğitim Portalı")
        st.write("Devam etmek için kayıtlı adınızı ve soyadınızı girin.")

        user_input: str = st.text_input("Ad Soyad").strip()
        if st.button("Giriş Yap", type="primary", use_container_width=True):
            users_db: dict[str, dict[str, Any]] = load_users_db()
            matched: str | None = next(
                (u for u in users_db if u.lower() == user_input.lower()),
                None,
            )
            if matched:
                login_user(matched)
                st.rerun()
            else:
                st.error("Kullanıcı bulunamadı. Lütfen yöneticinizle iletişime geçin.")

        with st.expander("⚙️ Yönetici Paneli"):
            admin_pass: str = st.text_input("Yönetici Şifresi", type="password")
            if admin_pass == "admin123":
                render_admin_panel()
            elif admin_pass:
                st.error("Hatalı yönetici şifresi.")


def render_sidebar() -> None:
    """Sol yan menüde sadece kullanıcının yetkili olduğu markaları logo ve isimle listeler."""
    allowed_brands: list[str] = get_allowed_brands(st.session_state["user_name"])

    if st.session_state["selected_brand"] not in allowed_brands:
        st.session_state["selected_brand"] = allowed_brands[0] if allowed_brands else None

    with st.sidebar:
        st.markdown("### 🎓 Operasyon Eğitimleri")
        st.caption(f"👤 {extract_display_name(st.session_state['user_name'])}")
        st.divider()
        st.markdown("**Marka Kategorileri**")

        if not allowed_brands:
            st.warning("Size atanmış bir marka bulunmuyor.")

        for brand_name in allowed_brands:
            info: dict[str, str] = BRANDS[brand_name]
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


def render_brand_content(brand_name: str | None) -> None:
    """Sağ ana alanda seçili markanın videolarını kartlar halinde gösterir."""
    if not brand_name:
        st.info("Görüntülemek için sol menüden yetkili olduğunuz bir marka seçin.")
        return

    video_dir: Path = VIDEOS_DIR / brand_name
    mp4_files: list[Path] = sorted(video_dir.glob("*.mp4")) if video_dir.exists() else []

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
