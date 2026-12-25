import base64
import json
import secrets
import smtplib
import time
import uuid
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import pandas as pd
import requests
import streamlit as st
from google import genai
from google.genai import errors, types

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
ANALYTICS_FILE: Path = BASE_DIR / "analytics.json"
LOGOS_DIR: Path = BASE_DIR / "logolar"
VIDEOS_DIR: Path = BASE_DIR / "videolar"
KB_DIR: Path = BASE_DIR / "bilgi_bankasi"

ALLOWED_LOGO_EXTS: set[str] = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
OTP_EXPIRE_SECONDS: int = 300  # Doğrulama kodu 5 dakika geçerli

# Kota (429) veya bulunamama (404) hatasında sırayla denenecek modeller
FALLBACK_MODELS: list[str] = [
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
]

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


def find_brand_logo(brand_name: str, expected_filename: str) -> Path | None:
    """logolar/ klasöründe uzantı ve büyük/küçük harf fark etmeksizin markanın logosunu bulur."""
    if not LOGOS_DIR.exists():
        return None

    direct_path: Path = LOGOS_DIR / expected_filename
    if direct_path.exists():
        return direct_path

    target_stem: str = Path(expected_filename).stem.lower()
    alt_stem: str = (
        brand_name.lower()
        .replace(" ", "_")
        .replace("ç", "c")
        .replace("ü", "u")
        .replace("ş", "s")
        .replace("ğ", "g")
        .replace("ı", "i")
        .replace("ö", "o")
    )

    for file_path in LOGOS_DIR.iterdir():
        if not file_path.is_file() or file_path.suffix.lower() not in ALLOWED_LOGO_EXTS:
            continue
        stem_lower: str = file_path.stem.lower()
        if stem_lower in {target_stem, alt_stem} or target_stem in stem_lower:
            return file_path

    return None


def _sync_users_to_github(
    users_db: dict[str, dict[str, Any]],
    commit_msg: str,
) -> tuple[bool, str]:
    """users.json içeriğini GitHub REST API üzerinden kalıcı olarak depoya commit eder."""
    token: str = st.secrets.get("GITHUB_TOKEN", "").strip()
    owner: str = st.secrets.get("GITHUB_OWNER", "tahsingrz19-ctrl").strip()
    repo: str = st.secrets.get("GITHUB_REPO", "egitim-portal-").strip()
    branch: str = st.secrets.get("GITHUB_BRANCH", "main").strip()

    if not token:
        return (
            False,
            "Streamlit Secrets içinde GITHUB_TOKEN tanımlı değil (yalnızca geçici kaydedildi).",
        )

    url: str = f"https://api.github.com/repos/{owner}/{repo}/contents/users.json"
    headers: dict[str, str] = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
    }

    sha: str | None = None
    try:
        get_resp = requests.get(url, headers=headers, params={"ref": branch}, timeout=20)
        if get_resp.status_code == 200:
            sha = get_resp.json().get("sha")
    except requests.RequestException as exc:
        return False, f"GitHub bağlantı hatası: {exc}"

    encoded_content: str = base64.b64encode(
        json.dumps(users_db, ensure_ascii=False, indent=2).encode("utf-8")
    ).decode("utf-8")

    payload: dict[str, Any] = {
        "message": commit_msg,
        "content": encoded_content,
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha

    try:
        put_resp = requests.put(url, headers=headers, json=payload, timeout=20)
        if put_resp.status_code in {200, 201}:
            return True, "Yetki kalıcı olarak GitHub'a kaydedildi."
        return False, f"GitHub kayıt hatası ({put_resp.status_code}): {put_resp.text}"
    except requests.RequestException as exc:
        return False, f"GitHub kayıt isteği başarısız: {exc}"


def log_event(
    email: str,
    event_type: str,
    brand: str = "",
    video_title: str = "",
) -> None:
    """Kullanıcı giriş ('login') veya video izleme ('video_view') olayını analytics.json'a kaydeder."""
    events: Any = load_json(ANALYTICS_FILE, [])
    if not isinstance(events, list):
        events = []
    events.append(
        {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "email": email.strip().lower(),
            "event_type": event_type,
            "brand": brand,
            "video_title": video_title,
        }
    )
    save_json(ANALYTICS_FILE, events)


def normalize_users_dict(raw_data: Any) -> dict[str, dict[str, Any]]:
    """users.json dosyası eski list veya dict formatında olsa da standart dict'e çevirir."""
    all_brands: list[str] = list(BRANDS.keys())
    normalized: dict[str, dict[str, Any]] = {}

    if isinstance(raw_data, list):
        for item in raw_data:
            key: str = str(item).strip().lower()
            if key:
                normalized[key] = {"role": "user", "brands": all_brands}
    elif isinstance(raw_data, dict):
        for key, value in raw_data.items():
            clean_key: str = str(key).strip().lower()
            if not clean_key:
                continue
            if isinstance(value, dict):
                brands: list[str] = value.get("brands", all_brands)
                role: str = str(value.get("role", "user"))
                normalized[clean_key] = {
                    "role": role,
                    "brands": [b for b in brands if b in BRANDS],
                }
            else:
                normalized[clean_key] = {"role": "user", "brands": all_brands}
    return normalized


def load_users_db() -> dict[str, dict[str, Any]]:
    """Kullanıcı veritabanını normalize edilmiş sözlük olarak döndürür."""
    return normalize_users_dict(load_json(USERS_FILE, {}))


def save_user_entry(
    email: str,
    brands: list[str],
    role: str = "user",
) -> tuple[bool, str]:
    """Kullanıcıyı hem yerel users.json'a hem de GitHub'a kalıcı olarak kaydeder."""
    db: dict[str, dict[str, Any]] = load_users_db()
    clean_email: str = email.strip().lower()
    if not clean_email:
        return False, "Geçersiz e-posta adresi."

    db[clean_email] = {"role": role, "brands": brands}
    save_json(USERS_FILE, db)
    return _sync_users_to_github(db, f"Yetki güncellendi: {clean_email}")


def delete_user_entry(email: str) -> tuple[bool, str]:
    """Kullanıcıyı hem yerel users.json'dan hem de GitHub'dan kalıcı olarak siler."""
    db: dict[str, dict[str, Any]] = load_users_db()
    clean_email: str = email.strip().lower()
    if clean_email not in db:
        return False, "Kullanıcı bulunamadı."

    db.pop(clean_email)
    save_json(USERS_FILE, db)
    return _sync_users_to_github(db, f"Yetki silindi: {clean_email}")


def get_allowed_brands(user_key: str) -> list[str]:
    """Kullanıcının erişim yetkisi olan markaları döndürür."""
    db: dict[str, dict[str, Any]] = load_users_db()
    matched_key: str | None = next(
        (k for k in db if k.lower() == user_key.lower()),
        None,
    )
    if matched_key is None:
        return list(BRANDS.keys())
    return db[matched_key].get("brands", list(BRANDS.keys()))


def extract_display_name(raw_user: Any) -> str:
    """Oturum verisi dict veya str olsa da temiz kullanıcı bilgisini döndürür."""
    if isinstance(raw_user, dict):
        return str(raw_user.get("user_key") or raw_user.get("name") or "Kullanıcı")
    return str(raw_user)


def format_video_title(file_name: str) -> str:
    """Dosya adını temiz ve okunabilir bir başlığa dönüştürür."""
    return Path(file_name).stem.replace("_", " ").replace("  ", " ").strip()


def generate_otp() -> str:
    """Kriptografik olarak güvenli 6 haneli doğrulama kodu üretir."""
    return f"{secrets.randbelow(1_000_000):06d}"


def send_gmail_otp(to_email: str, code: str) -> tuple[bool, str]:
    """Gmail SMTP_SSL (port 465) üzerinden 6 haneli doğrulama kodu gönderir."""
    smtp_host: str = st.secrets.get("SMTP_HOST", "smtp.gmail.com")
    smtp_port: int = int(st.secrets.get("SMTP_PORT", 465))
    smtp_user: str = st.secrets.get("SMTP_USER", "")
    smtp_pass: str = str(st.secrets.get("SMTP_PASSWORD", "")).replace(" ", "")

    if not smtp_user or not smtp_pass:
        return False, "Streamlit Secrets içinde SMTP_USER veya SMTP_PASSWORD tanımlı değil."

    msg = EmailMessage()
    msg["Subject"] = "Operasyon Eğitim Portalı - Giriş Doğrulama Kodunuz"
    msg["From"] = smtp_user
    msg["To"] = to_email
    msg.set_content(
        f"Merhaba,\n\n"
        f"Operasyon Eğitim Portalı giriş doğrulama kodunuz: {code}\n\n"
        f"Bu kod 5 dakika süreyle geçerlidir. Eğer bu işlemi siz başlatmadıysanız bu e-postayı dikkate almayın."
    )

    try:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return True, "Doğrulama kodu e-posta adresinize gönderildi."
    except smtplib.SMTPAuthenticationError:
        return (
            False,
            "Gmail kimlik doğrulaması başarısız. Normal şifre yerine Google Uygulama Şifresi kullandığınızdan emin olun.",
        )
    except Exception as exc:
        return False, f"E-posta gönderilemedi: {exc}"


def load_knowledge_base() -> str:
    """bilgi_bankasi klasöründeki tüm .txt ve .md dosyalarını birleştirir."""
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


def ask_gemini_assistant(user_question: str, kb_content: str = "") -> str:
    """Çoklu model fallback, önbellek ve arama izolasyonu ile 429 kota hatalarını aşar."""
    api_key: str | None = st.secrets.get("GEMINI_API_KEY")
    if not api_key:
        return "GEMINI_API_KEY gizli anahtarı tanımlı değil."

    cache_key: str = f"qa_cache_{user_question.strip().lower()}"
    if cache_key in st.session_state:
        return st.session_state[cache_key]

    base_instruction: str = (
        "Sen yardımcı, net ve Türkçe yanıt veren bir operasyon eğitim asistanısın."
    )
    if kb_content.strip():
        system_instruction: str = (
            f"{base_instruction}\n\n"
            "Eğer soru kurum içi süreçlerle ilgiliyse öncelikle aşağıdaki BİLGİ BANKASI içeriğine dayan:\n"
            f"{kb_content}"
        )
    else:
        system_instruction = base_instruction

    client = genai.Client(api_key=api_key)

    for model_name in FALLBACK_MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=user_question,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0.3,
                ),
            )
            if response.text:
                st.session_state[cache_key] = response.text
                return response.text
        except errors.APIError as exc:
            if exc.code in {404, 429}:
                time.sleep(0.5)
                continue
            return f"API Hatası ({model_name}): {exc}"
        except Exception:
            continue

    try:
        response = client.models.generate_content(
            model=FALLBACK_MODELS[0],
            contents=user_question,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=[types.Tool(google_search=types.GoogleSearch())],
                temperature=0.3,
            ),
        )
        if response.text:
            st.session_state[cache_key] = response.text
            return response.text
    except Exception:
        pass

    return (
        "Tüm modellerde ücretsiz API kotası (429) dolu görünüyor. "
        "Lütfen 1 dakika bekleyip tekrar deneyin veya Google AI Studio'dan "
        "yeni bir API anahtarı / faturalandırma planı kontrol edin."
    )


# --- Oturum Yönetimi ---
def init_session() -> None:
    """URL query parametresinden oturumu geri yükler ve state değişkenlerini hazırlar."""
    defaults: dict[str, Any] = {
        "authenticated": False,
        "user_name": "",
        "selected_brand": next(iter(BRANDS)),
        "selected_video_path": None,
        "pending_otp": None,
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


def login_user(email: str) -> None:
    """Kullanıcıyı doğrular, kalıcı oturum anahtarı oluşturur ve giriş olayını loglar."""
    token: str = str(uuid.uuid4())
    sessions: dict[str, Any] = load_json(SESSIONS_FILE, {})
    sessions[token] = email
    save_json(SESSIONS_FILE, sessions)

    log_event(email=email, event_type="login")

    allowed: list[str] = get_allowed_brands(email)
    st.session_state["authenticated"] = True
    st.session_state["user_name"] = extract_display_name(email)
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
    st.session_state["pending_otp"] = None


# --- Raporlama Arayüzü ---
def render_analytics_dashboard() -> None:
    """Yönetici paneli için giriş ve video izlenme raporlama ekranını çizer."""
    events: Any = load_json(ANALYTICS_FILE, [])
    if not isinstance(events, list) or not events:
        st.info("Henüz kaydedilmiş giriş veya video izleme verisi bulunmuyor.")
        return

    df: pd.DataFrame = pd.DataFrame(events)

    login_df: pd.DataFrame = df[df["event_type"] == "login"]
    view_df: pd.DataFrame = df[df["event_type"] == "video_view"]

    m1, m2, m3 = st.columns(3)
    m1.metric("Toplam Giriş", len(login_df))
    m2.metric("Toplam Video İzleme", len(view_df))
    m3.metric("Aktif Kullanıcı", int(df["email"].nunique()))

    st.divider()

    f1, f2 = st.columns(2)
    all_emails: list[str] = ["Tümü"] + sorted(df["email"].unique().tolist())
    selected_email: str = f1.selectbox("Kullanıcı Filtresi", all_emails, key="rep_email")

    filtered_df: pd.DataFrame = (
        df if selected_email == "Tümü" else df[df["email"] == selected_email]
    )

    if not view_df.empty:
        all_brands: list[str] = ["Tümü"] + sorted(
            [b for b in view_df["brand"].unique().tolist() if b]
        )
        selected_brand: str = f2.selectbox("Marka Filtresi", all_brands, key="rep_brand")
        if selected_brand != "Tümü":
            filtered_df = filtered_df[
                (filtered_df["brand"] == selected_brand)
                | (filtered_df["event_type"] == "login")
            ]

    st.markdown("#### 👤 Kullanıcı Giriş Özeti")
    f_logins: pd.DataFrame = filtered_df[filtered_df["event_type"] == "login"]
    if not f_logins.empty:
        login_summary: pd.DataFrame = (
            f_logins.groupby("email", as_index=False)
            .agg(
                giris_sayisi=("timestamp", "count"),
                son_giris=("timestamp", "max"),
            )
            .sort_values("giris_sayisi", ascending=False)
            .rename(
                columns={
                    "email": "E-posta",
                    "giris_sayisi": "Giriş Sayısı",
                    "son_giris": "Son Giriş Tarihi",
                }
            )
        )
        st.dataframe(login_summary, use_container_width=True, hide_index=True)
    else:
        st.caption("Seçili filtreye ait giriş kaydı yok.")

    st.markdown("#### 🎬 Video İzlenme Detayı (Kullanıcı Bazlı)")
    f_views: pd.DataFrame = filtered_df[filtered_df["event_type"] == "video_view"]
    if not f_views.empty:
        view_summary: pd.DataFrame = (
            f_views.groupby(["email", "brand", "video_title"], as_index=False)
            .agg(
                izlenme_sayisi=("timestamp", "count"),
                son_izleme=("timestamp", "max"),
            )
            .sort_values("izlenme_sayisi", ascending=False)
            .rename(
                columns={
                    "email": "E-posta",
                    "brand": "Marka",
                    "video_title": "Video Adı",
                    "izlenme_sayisi": "İzlenme Sayısı",
                    "son_izleme": "Son İzleme",
                }
            )
        )
        st.dataframe(view_summary, use_container_width=True, hide_index=True)

        st.markdown("#### 📈 En Çok İzlenen Videolar")
        st.bar_chart(f_views["video_title"].value_counts().head(10))
    else:
        st.caption("Seçili filtreye ait video izleme kaydı yok.")

    csv_bytes: bytes = filtered_df.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        label="📥 Detaylı Raporu İndir (CSV / Excel)",
        data=csv_bytes,
        file_name=f"egitim_raporu_{datetime.now().strftime('%Y%m%d')}.csv",
        mime="text/csv",
        type="primary",
        use_container_width=True,
    )


# --- Arayüz Bileşenleri ---
def render_admin_panel() -> None:
    """Kullanıcı ekleme, kalıcı GitHub yetkilendirme ve raporlama sekmelerini sunar."""
    users_db: dict[str, dict[str, Any]] = load_users_db()
    all_brand_names: list[str] = list(BRANDS.keys())

    stat1, stat2 = st.columns(2)
    stat1.metric("Yetkili E-posta", len(users_db))
    stat2.metric("Aktif Marka", len(all_brand_names))

    tab_add, tab_manage, tab_reports = st.tabs(
        ["➕ Yeni E-posta Ekle", "📋 Kayıtlı Kullanıcılar & Yetkiler", "📊 Raporlama"]
    )

    with tab_add:
        with st.container(border=True):
            new_email: str = st.text_input(
                "E-posta Adresi",
                placeholder="ornek@gmail.com",
                key="admin_new_user_email",
            ).strip().lower()

            selected_brands: list[str] = st.multiselect(
                "Erişebileceği Markalar",
                options=all_brand_names,
                default=all_brand_names,
                key="admin_new_user_brands",
            )

            if st.button("Kullanıcıyı Kaydet", type="primary", use_container_width=True):
                if not new_email or "@" not in new_email:
                    st.warning("Lütfen geçerli bir e-posta adresi girin.")
                elif not selected_brands:
                    st.warning("Lütfen en az bir marka seçin.")
                elif new_email in users_db:
                    st.error(
                        f"'{new_email}' zaten kayıtlı. Yetkisini yan sekmeden güncelleyebilirsiniz."
                    )
                else:
                    ok, status_msg = save_user_entry(new_email, selected_brands)
                    if ok:
                        st.success(f"'{new_email}' eklendi. {status_msg}")
                    else:
                        st.warning(status_msg)
                    st.rerun()

    with tab_manage:
        if not users_db:
            st.info("Henüz kayıtlı e-posta bulunmuyor.")
        else:
            for idx, (u_email, u_data) in enumerate(sorted(users_db.items())):
                current_brands: list[str] = u_data.get("brands", all_brand_names)

                with st.container(border=True):
                    header_col, del_col = st.columns([4, 1], vertical_alignment="center")
                    with header_col:
                        st.markdown(f"**📧 {u_email}**")
                        st.caption(
                            f"Yetkili Marka: {len(current_brands)} / {len(all_brand_names)}"
                        )
                    with del_col:
                        if st.button("🗑️ Sil", key=f"del_user_{idx}", use_container_width=True):
                            ok, status_msg = delete_user_entry(u_email)
                            if not ok:
                                st.warning(status_msg)
                            st.rerun()

                    updated_brands: list[str] = st.multiselect(
                        "Marka Yetkileri",
                        options=all_brand_names,
                        default=[b for b in current_brands if b in all_brand_names],
                        key=f"edit_brands_{idx}",
                        label_visibility="collapsed",
                    )

                    if set(updated_brands) != set(current_brands):
                        if st.button(
                            "💾 Yetkileri Güncelle",
                            key=f"save_brands_{idx}",
                            type="primary",
                        ):
                            ok, status_msg = save_user_entry(u_email, updated_brands)
                            if ok:
                                st.success(f"'{u_email}' yetkileri güncellendi. {status_msg}")
                            else:
                                st.warning(status_msg)
                            st.rerun()

    with tab_reports:
        render_analytics_dashboard()


def render_floating_assistant() -> None:
    """Sağ alt köşede sabit duran Gemini destek widget'ını çizer."""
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
        st.caption("Akıllı model geçişli asistan (Bilgi bankası + genel bilgi).")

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
    """Gmail + 6 haneli OTP doğrulama akışını ve yönetici panelini gösterir."""
    _, center, _ = st.columns([1, 2.2, 1])
    with center:
        st.title("🎓 Operasyon Eğitim Portalı")
        st.write("Devam etmek için yetkili e-posta adresinizle doğrulama yapın.")

        if st.session_state["pending_otp"] is None:
            email_input: str = st.text_input(
                "E-posta Adresi",
                placeholder="ad.soyad@gmail.com",
            ).strip().lower()

            if st.button("Doğrulama Kodu Gönder", type="primary", use_container_width=True):
                users_db: dict[str, dict[str, Any]] = load_users_db()
                if email_input not in users_db:
                    st.error("Bu e-posta adresi yetkili listesinde bulunamadı.")
                else:
                    code: str = generate_otp()
                    ok, msg = send_gmail_otp(email_input, code)
                    if ok:
                        st.session_state["pending_otp"] = {
                            "email": email_input,
                            "code": code,
                            "expires_at": time.time() + OTP_EXPIRE_SECONDS,
                        }
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)
        else:
            pending: dict[str, Any] = st.session_state["pending_otp"]
            st.info(f"**{pending['email']}** adresine gönderilen 6 haneli kodu girin.")
            code_input: str = st.text_input("Doğrulama Kodu", max_chars=6).strip()

            col_ok, col_back = st.columns(2)
            with col_ok:
                if st.button("Doğrula ve Giriş Yap", type="primary", use_container_width=True):
                    if time.time() > pending["expires_at"]:
                        st.session_state["pending_otp"] = None
                        st.error("Kodun süresi doldu. Lütfen tekrar kod isteyin.")
                    elif secrets.compare_digest(code_input, pending["code"]):
                        verified_email: str = pending["email"]
                        st.session_state["pending_otp"] = None
                        login_user(verified_email)
                        st.rerun()
                    else:
                        st.error("Hatalı doğrulama kodu.")
            with col_back:
                if st.button("Farklı E-posta Gir", use_container_width=True):
                    st.session_state["pending_otp"] = None
                    st.rerun()

        with st.expander("⚙️ Yönetici Paneli"):
            admin_pass: str = st.text_input("Yönetici Şifresi", type="password")
            if admin_pass == "admin123":
                render_admin_panel()
            elif admin_pass:
                st.error("Hatalı yönetici şifresi.")


def render_sidebar() -> None:
    """Sol yan menüde yetkili markaları büyük, net logolarla ve taşmayan butonlarla listeler."""
    allowed_brands: list[str] = get_allowed_brands(st.session_state["user_name"])

    if st.session_state["selected_brand"] not in allowed_brands:
        st.session_state["selected_brand"] = allowed_brands[0] if allowed_brands else None

    with st.sidebar:
        st.markdown("### 🎓 Operasyon Eğitimleri")
        st.caption(f"📧 {extract_display_name(st.session_state['user_name'])}")
        st.divider()
        st.markdown("**Marka Kategorileri**")

        if not allowed_brands:
            st.warning("Size atanmış bir marka bulunmuyor.")

        # Logo kutularını hizalamak ve en-boy oranını korumak için CSS
        st.markdown(
            """
            <style>
            section[data-testid="stSidebar"] div[data-testid="stImage"] img {
                object-fit: contain;
                max-height: 44px;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )

        for brand_name in allowed_brands:
            info: dict[str, str] = BRANDS[brand_name]
            is_active: bool = st.session_state["selected_brand"] == brand_name
            logo_path: Path | None = find_brand_logo(brand_name, info["logo"])

            # [1.3, 2.7] oranı logoya net alan açarken isim butonunu daraltmaz
            logo_col, btn_col = st.columns([1.3, 2.7], vertical_alignment="center")
            with logo_col:
                if logo_path is not None:
                    st.image(str(logo_path), width=52)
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
    """Sağ ana alanda seçili markanın videolarını kartlar halinde gösterir ve izlemeleri loglar."""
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
                    log_event(
                        email=st.session_state["user_name"],
                        event_type="video_view",
                        brand=brand_name,
                        video_title=title,
                    )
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
