import os, io, time, math
import pandas as pd
import streamlit as st

# ---- Secrets → ENV bridge ----
try:
    os.environ.setdefault("OPENAI_API_KEY", st.secrets.get("OPENAI_API_KEY",""))
except Exception:
    pass

st.set_page_config(page_title="MenuMagic — AI Menu Builder", page_icon="🍽️", layout="wide")
st.title("🍽️ MenuMagic — AI Menu Titles / Descriptions / Pricing")
st.caption("Upload menu CSV → AI titles, 1-line descriptions (≤120 chars), smart prices & tags. CSV/TXT export. (OpenAI optional)")

# ---------------- OpenAI helper ----------------
def ai_text(prompt: str, system: str = "", temperature: float = 0.6, max_tokens: int = 900):
    key = os.getenv("OPENAI_API_KEY") or st.session_state.get("OPENAI_API_KEY","")
    if not key:
        return None, "Missing OPENAI_API_KEY"
    try:
        from openai import OpenAI, RateLimitError
        client = OpenAI(api_key=key)
        delay, last = 1.0, None
        for _ in range(5):
            try:
                r = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[{"role":"system","content":system},{"role":"user","content":prompt}],
                    temperature=temperature, max_tokens=max_tokens
                )
                return (r.choices[0].message.content or "").strip(), None
            except RateLimitError as e:
                last = str(e); time.sleep(delay); delay = min(delay*1.8, 12)
        return None, last or "Rate limited"
    except Exception as e:
        return None, str(e)

# ---------------- Fallback generators ----------------
def fallback_title(name, cuisine, tone):
    base = (name or "Dish").strip().title()
    if tone == "Premium": return f"{base} — Chef’s Special"
    if tone == "Desi":    return f"{base} (Ghar-jaisa)"
    if tone == "Trendy":  return f"{base} ✨"
    return base

def fallback_desc(name, ingredients, cuisine, spice, tone, veg):
    bits = []
    if ingredients: bits.append(ingredients)
    if veg: bits.append("veg-friendly")
    if spice and str(spice).strip():
        bits.append(f"spice: {spice}")
    line = ", ".join([b for b in bits if b]) or "fresh & flavorful"
    if tone == "Premium": line = "artisan, small-batch; " + line
    if tone == "Desi":    line = "ghar-jaisa swad; " + line
    return (f"{name}: {line}")[:120]

def suggest_price(base_cost, margin_pct, rounding, min_price):
    try:
        cost = float(str(base_cost).replace(",","").strip())
    except Exception:
        cost = None
    if cost is None or cost <= 0:
        p = max(min_price, 300)  # sane default
    else:
        p = cost * (1 + (margin_pct/100.0))
    # round to nearest 10/50
    if rounding == "Nearest 10":
        p = round(p/10)*10
    elif rounding == "Nearest 50":
        p = round(p/50)*50
    elif rounding == "Ceil 10":
        p = math.ceil(p/10)*10
    elif rounding == "Ceil 50":
        p = math.ceil(p/50)*50
    return max(p, min_price)

def tagify(cuisine, veg, spice):
    tags = []
    if cuisine: tags.append("#" + cuisine.lower().replace(" ",""))
    if veg: tags.append("#veg")
    else: tags.append("#nonveg")
    if spice: tags.append("#spice" + str(spice).replace(" ", ""))
    tags += ["#fresh", "#tasty"]
    return " ".join(tags[:5])

# ---------------- Sidebar ----------------
with st.sidebar:
    st.header("Settings")
    st.session_state["OPENAI_API_KEY"] = st.text_input("OPENAI_API_KEY (optional)", os.getenv("OPENAI_API_KEY",""), type="password")
    tone = st.selectbox("Tone", ["Casual","Premium","Desi","Trendy"], index=0)
    lang = st.selectbox("Language", ["Mix (Roman Urdu + English)","English only"], index=0)
    st.caption("No API key? Fallback copy auto use ho jayega.")

# ---------------- Inputs ----------------
st.write("**CSV columns (suggested):** `name,category,ingredients,base_cost,cuisine,spice_level,veg`")
file = st.file_uploader("Upload menu CSV", type=["csv"])

colA, colB, colC = st.columns(3)
with colA:
    margin_pct = st.slider("Target margin %", 10, 80, 45, step=5)
with colB:
    rounding = st.selectbox("Price rounding", ["Nearest 10","Nearest 50","Ceil 10","Ceil 50"], index=0)
with colC:
    min_price = st.number_input("Min price (PKR)", 100, 2000, 250, step=10)

include_combo = st.checkbox("Suggest simple combos (fries+drink etc.)", True)

# ---------------- Generate ----------------
if file and st.button("🚀 Build Menu", type="primary", use_container_width=True):
    df = pd.read_csv(file).fillna("")
    if df.empty:
        st.error("CSV empty."); st.stop()

    out_rows = []
    with st.spinner("Crafting titles, descriptions & prices…"):
        for _, r in df.iterrows():
            name = str(r.get("name","")).strip()
            category = str(r.get("category","")).strip()
            ingredients = str(r.get("ingredients","")).strip()
            cuisine = str(r.get("cuisine","")).strip()
            spice = str(r.get("spice_level","")).strip()
            veg = str(r.get("veg","")).strip().lower() in ("1","true","yes","y","veg","vegetarian")

            # AI prompt (optional)
            prompt = f"""
Write a short menu entry.
Return two lines only:
Title: (<=50 chars) a punchy title for menu board
Desc: (<=120 chars) one-line description for customers
Context:
- Dish name: {name}
- Category: {category}
- Ingredients: {ingredients}
- Cuisine: {cuisine}
- Spice level: {spice}
- Veg: {"Yes" if veg else "No"}
Tone: {tone}. Language: {"Roman Urdu + English mix" if lang.startswith("Mix") else "English only"}.
Avoid emojis, avoid ALL CAPS, keep it appetizing & clear.
"""
            text, err = ai_text(prompt, system="You are a concise restaurant copywriter.")
            if err or not text:
                t = fallback_title(name or "Dish", cuisine, tone)
                d = fallback_desc(name or "Dish", ingredients, cuisine, spice, tone, veg)
            else:
                # parse two lines
                t, d = "", ""
                for line in [x.strip() for x in text.splitlines() if x.strip()]:
                    low = line.lower()
                    if low.startswith("title"):
                        t = line.split(":",1)[-1].strip()
                    elif low.startswith("desc"):
                        d = line.split(":",1)[-1].strip()
                if not t: t = fallback_title(name or "Dish", cuisine, tone)
                if not d: d = fallback_desc(name or "Dish", ingredients, cuisine, spice, tone, veg)
                t = t[:50]; d = d[:120]

            price = suggest_price(r.get("base_cost",""), margin_pct, rounding, min_price)
            tags = tagify(cuisine, veg, spice)

            out_rows.append({
                **r.to_dict(),
                "ai_title": t,
                "ai_desc": d,
                "ai_price": int(price),
                "ai_tags": tags
            })

    out = pd.DataFrame(out_rows)
    st.success(f"Done: {len(out)} items.")
    st.dataframe(out[["category","ai_title","ai_desc","ai_price","ai_tags"] + [c for c in df.columns if c not in ("ai_title","ai_desc","ai_price","ai_tags")]], use_container_width=True)

    # Simple combos
    if include_combo:
        try:
            mains = out[out["category"].str.lower().str.contains("burger|wrap|biryani|pizza|entree", regex=True, na=False)]
            combos = []
            for _, r in mains.head(10).iterrows():
                combos.append({
                    "category": "Combo",
                    "ai_title": f"{r['ai_title']} + Fries + Drink",
                    "ai_desc": f"Popular combo — {r['ai_title']} with fries & soft drink",
                    "ai_price": int(round(r["ai_price"] * 1.35 / 10) * 10),
                    "ai_tags": r["ai_tags"] + " #combo"
                })
            if combos:
                st.subheader("🥤 Suggested Combos")
                st.dataframe(pd.DataFrame(combos), use_container_width=True)
        except Exception:
            pass

    # Downloads
    buf = io.BytesIO(); out.to_csv(buf, index=False, encoding="utf-8")
    st.download_button("⬇️ Download menu_ai.csv", buf.getvalue(), "menu_ai.csv", "text/csv")

    # Pretty TXT (print-friendly draft)
    lines = []
    for cat, grp in out.groupby(out["category"].fillna("Menu")):
        lines.append(f"\n== {cat} ==")
        for r in grp.itertuples():
            lines.append(f"{r.ai_title} — Rs {r.ai_price}\n  {r.ai_desc}")
    st.download_button("⬇️ Download menu_board.txt", "\n".join(lines).encode("utf-8"), "menu_board.txt", "text/plain")

st.markdown("---")
st.caption("Tip: Pricing = cost × (1+margin%). Rounding rules apply. You can tweak per-item after export.")
