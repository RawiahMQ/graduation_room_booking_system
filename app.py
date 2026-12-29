import streamlit as st
import psycopg2
import pandas as pd
from datetime import datetime, time

# --- 1. إعدادات الصفحة واللغة العربية ---
st.set_page_config(page_title="نظام حجز القاعات والمعامل", layout="wide")
st.markdown("""
    <style>
    .main, .stApp { direction: rtl; text-align: right; }
    div[data-testid="stSidebar"] { direction: rtl; text-align: right; }
    </style>
""", unsafe_allow_html=True)

# --- 2. دالة الاتصال بقاعدة بيانات PostgreSQL (Supabase) ---
def get_connection():
    if "DATABASE_URL" in st.secrets:
        return psycopg2.connect(st.secrets["DATABASE_URL"])
    pooler_host = "aws-1-ap-southeast-1" + ".pooler.supabase.com"
    return psycopg2.connect(
        host=pooler_host,
        port="5432",
        database="postgres",
        user="postgres.urtroskrazlnryhrczxu",
        password="RAW-070588rr",
        sslmode="require",
    )

    
# --- 3. إدارة الجلسة وتسجيل الدخول ---
if "user" not in st.session_state:
    st.session_state.user = None

def login(username, password):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, full_name, role FROM users WHERE username=%s AND password=%s",
        (username, password),
    )
    user = cur.fetchone()
    conn.close()
    return user

# --- واجهة تسجيل الدخول ---
if st.session_state.user is None:
    st.title("🏛️ نظام حجز القاعات والمعامل - الكلية التطبيقية")
    st.subheader("تسجيل الدخول")
    with st.form("login_form"):
        username = st.text_input("اسم المستخدم / الرقم الوظيفي")
        password = st.text_input("كلمة المرور", type="password")
        submit = st.form_submit_button("دخول")
        if submit:
            user_data = login(username, password)
            if user_data:
                st.session_state.user = {"id": user_data[0], "name": user_data[1], "role": user_data[2]}
                st.rerun()
            else:
                st.error("❌ بيانات الدخول غير صحيحة!")
    st.stop()

# --- 4. القائمة الجانبية بعد تسجيل الدخول ---
user = st.session_state.user
st.sidebar.title(f"مرحباً، {user['name']}")
st.sidebar.info(f"الصلاحية: {user['role']}")

menu = ["البحث عن القاعات", "📋 حجوزاتي"]

if user["role"] == "Admin":
    menu.extend(["⚙️ إدارة القاعات والمعامل", "✅ مراجعة الطلبات", "👥 إدارة المستخدمين"])

choice = st.sidebar.radio("القائمة الرئيسية:", menu)
if st.sidebar.button("تسجيل الخروج"):
    st.session_state.user = None
    st.rerun()

conn = get_connection()

# --- 5. البحث عن القاعات ---
if choice == "البحث عن القاعات":
    st.header("البحث عن القاعات")
    col1, col2, col3, col4 = st.columns(4)
    search_date = col1.date_input("اختر التاريخ:", datetime.today())
    min_cap = col2.number_input("الحد الأدنى للسعة:", min_value=1, value=10)
    room_type = col3.selectbox("نوع المكان:", ["الكل", "قاعة دراسية", "معمل حاسب", "قاعة اجتماعات"])
    eq_search = col4.text_input("بحث في التجهيزات (مثل: PC):")

    # 1) القاعات النشطة المتاحة (بدون حجز معتمد أو طلب معلق في التاريخ المختار)
    avail_query = """
        SELECT r.room_id, r.room_code AS الرمز, r.room_name AS الاسم, r.building AS المبنى,
               r.room_type AS النوع, r.capacity AS السعة, r.equipment AS التجهيزات
        FROM rooms r
        WHERE r.is_active = TRUE
          AND r.capacity >= %s
          AND NOT EXISTS (
              SELECT 1 FROM bookings b
              WHERE b.room_id = r.room_id
                AND b.booking_date = %s
                AND b.status IN ('Approved', 'Pending')
          )
    """
    avail_params = [min_cap, search_date]
    if room_type != "الكل":
        avail_query += " AND r.room_type = %s"
        avail_params.append(room_type)
    if eq_search:
        avail_query += " AND r.equipment ILIKE %s"
        avail_params.append(f"%{eq_search}%")
    avail_query += " ORDER BY r.room_code"

    df_available = pd.read_sql(avail_query, conn, params=avail_params)
    st.subheader(f"1️⃣ القاعات المتاحة ليوم ({search_date}):")
    if df_available.empty:
        st.error("❌ لا توجد قاعات خالية بالكامل مطابقة لمعايير البحث في هذا التاريخ.")
    else:
        st.success(f"✅ يوجد ({len(df_available)}) قاعة/معمل متاح بدون حجوزات أو طلبات معلقة.")
        st.dataframe(df_available.drop(columns=["room_id"]), use_container_width=True)

    # 2) الحجوزات المعتمدة فقط (Approved) — تظهر للجميع
    if user["role"] == "Admin":
        approved_query = """
            SELECT r.room_code AS رمز_القاعة, r.room_name AS اسم_القاعة,
                   b.start_time AS البداية, b.end_time AS النهاية,
                   b.purpose AS الغرض, u.full_name AS الحاجز, b.status AS الحالة
            FROM bookings b
            JOIN rooms r ON b.room_id = r.room_id
            JOIN users u ON b.user_id = u.user_id
            WHERE r.is_active = TRUE
              AND r.capacity >= %s
              AND b.booking_date = %s
              AND b.status = 'Approved'
        """
    else:
        approved_query = """
            SELECT r.room_code AS رمز_القاعة, r.room_name AS اسم_القاعة,
                   b.start_time AS البداية, b.end_time AS النهاية,
                   b.purpose AS الغرض, b.status AS الحالة
            FROM bookings b
            JOIN rooms r ON b.room_id = r.room_id
            WHERE r.is_active = TRUE
              AND r.capacity >= %s
              AND b.booking_date = %s
              AND b.status = 'Approved'
        """

    approved_params = [min_cap, search_date]
    if room_type != "الكل":
        approved_query += " AND r.room_type = %s"
        approved_params.append(room_type)
    if eq_search:
        approved_query += " AND r.equipment ILIKE %s"
        approved_params.append(f"%{eq_search}%")
    approved_query += " ORDER BY r.room_code, b.start_time"

    df_approved = pd.read_sql(approved_query, conn, params=approved_params)
    st.subheader(f"2️⃣ الحجوزات المعتمدة ليوم ({search_date}):")
    if df_approved.empty:
        st.info("لا توجد حجوزات معتمدة في هذا التاريخ.")
    else:
        st.success(f"📌 يوجد ({len(df_approved)}) حجز معتمد في هذا التاريخ.")
        st.dataframe(df_approved, use_container_width=True)
    # 3) الطلبات المعلقة (Pending) — بعنوان مختلف للأدمن عن الموظفين والدكاترة
    if user["role"] == "Admin":
        pending_cal_query = """
            SELECT r.room_code AS رمز_القاعة, r.room_name AS اسم_القاعة,
                   b.start_time AS البداية, b.end_time AS النهاية,
                   b.purpose AS الغرض, u.full_name AS مقدم_الطلب,
                   'في انتظار الرد' AS الحالة
            FROM bookings b
            JOIN rooms r ON b.room_id = r.room_id
            JOIN users u ON b.user_id = u.user_id
            WHERE r.is_active = TRUE
              AND r.capacity >= %s
              AND b.booking_date = %s
              AND b.status = 'Pending'
        """
        pending_title = f"3️⃣ في انتظار الرد ليوم ({search_date}):"
    else:
        pending_cal_query = """
            SELECT r.room_code AS رمز_القاعة, r.room_name AS اسم_القاعة,
                   b.start_time AS البداية, b.end_time AS النهاية,
                   b.purpose AS الغرض, b.status AS الحالة
            FROM bookings b
            JOIN rooms r ON b.room_id = r.room_id
            WHERE r.is_active = TRUE
              AND r.capacity >= %s
              AND b.booking_date = %s
              AND b.status = 'Pending'
        """
        pending_title = f"3️⃣ طلبات معلقة (Pending) ليوم ({search_date}):"

    pending_params = [min_cap, search_date]
    if room_type != "الكل":
        pending_cal_query += " AND r.room_type = %s"
        pending_params.append(room_type)
    if eq_search:
        pending_cal_query += " AND r.equipment ILIKE %s"
        pending_params.append(f"%{eq_search}%")
    pending_cal_query += " ORDER BY r.room_code, b.start_time"

    df_pending_cal = pd.read_sql(pending_cal_query, conn, params=pending_params)
    st.subheader(pending_title)
    if df_pending_cal.empty:
        st.info("لا توجد طلبات معلقة في هذا التاريخ.")
    else:
        st.warning(f"⏳ يوجد ({len(df_pending_cal)}) طلب قيد الدراسة في هذا التاريخ.")
        st.dataframe(df_pending_cal, use_container_width=True)

    # 4) القاعات غير المتاحة (معطلة للصيانة) — تظهر للجميع ولا يمكن الحجز عليها
    inactive_query = """
        SELECT r.room_code AS الرمز, r.room_name AS الاسم, r.building AS المبنى,
               r.room_type AS النوع, r.capacity AS السعة, r.equipment AS التجهيزات,
               'غير متاحة (معطلة للصيانة)' AS الحالة
        FROM rooms r
        WHERE r.is_active = FALSE
          AND r.capacity >= %s
    """
    inactive_params = [min_cap]
    if room_type != "الكل":
        inactive_query += " AND r.room_type = %s"
        inactive_params.append(room_type)
    if eq_search:
        inactive_query += " AND r.equipment ILIKE %s"
        inactive_params.append(f"%{eq_search}%")
    inactive_query += " ORDER BY r.room_code"

    df_inactive = pd.read_sql(inactive_query, conn, params=inactive_params)
    st.subheader("4️⃣ قاعات غير متاحة (معطلة للصيانة):")
    if df_inactive.empty:
        st.info("لا توجد قاعات معطلة للصيانة مطابقة لمعايير البحث.")
    else:
        st.error(f"🚫 يوجد ({len(df_inactive)}) قاعة/معمل غير متاح ولا يمكن الحجز عليه.")
        st.dataframe(df_inactive, use_container_width=True)

    # 5) رفع طلب حجز من نفس الصفحة (للأدمن وغير الأدمن — القاعات النشطة فقط)
    st.divider()
    st.subheader(f"الحجز من هنا — ليوم ({search_date})")
    quick_query = """
        SELECT room_id, room_code, room_name, capacity
        FROM rooms
        WHERE is_active = TRUE AND capacity >= %s
    """
    quick_params = [min_cap]
    if room_type != "الكل":
        quick_query += " AND room_type = %s"
        quick_params.append(room_type)
    if eq_search:
        quick_query += " AND equipment ILIKE %s"
        quick_params.append(f"%{eq_search}%")
    quick_query += " ORDER BY room_code"

    quick_rooms_df = pd.read_sql(quick_query, conn, params=quick_params)
    if quick_rooms_df.empty:
        st.info("لا توجد قاعات نشطة متاحة للحجز وفق معايير البحث الحالية.")
    else:
        available_ids = set(df_available["room_id"].tolist()) if not df_available.empty else set()
        quick_options = {
            f"{row['room_code']} - {row['room_name']} (السعة: {row['capacity']}) — {'متاحة بالكامل' if row['room_id'] in available_ids else 'عليها حجز معتمد أو طلب معلق'}": (
                int(row["room_id"]),
                int(row["capacity"]),
            )
            for _, row in quick_rooms_df.iterrows()
        }
        with st.form("quick_booking_form"):
            chosen_label = st.selectbox("اختر القاعة المطلوبة (القاعات النشطة فقط):", list(quick_options.keys()))
            qc1, qc2, qc3 = st.columns(3)
            q_start = qc1.time_input("وقت البداية:", time(8, 0), key="quick_start")
            q_end = qc2.time_input("وقت النهاية:", time(10, 0), key="quick_end")
            q_attendees = qc3.number_input("عدد الطلاب / الحضور:", min_value=1, value=int(min_cap), key="quick_att")
            q_purpose = st.text_input("الغرض من الحجز:", key="quick_purpose")
            q_submit = st.form_submit_button("تأكيد وإرسال الطلب")

            if q_submit:
                q_room_id, q_room_cap = quick_options[chosen_label]
                cur = conn.cursor()
                cur.execute("SELECT is_active FROM rooms WHERE room_id = %s", (q_room_id,))
                room_row = cur.fetchone()
                if not room_row or not room_row[0]:
                    st.error("❌ هذه القاعة غير متاحة (معطلة للصيانة) ولا يمكن الحجز عليها.")
                elif q_end <= q_start:
                    st.error("❌ خطأ: يجب أن يكون وقت النهاية بعد وقت البداية!")
                elif q_attendees > q_room_cap:
                    st.error(f"❌ القاعة لا تستوعب هذا العدد! سعة القاعة ({q_room_cap}) وعدد الطلاب ({q_attendees}).")
                elif not q_purpose.strip():
                    st.error("❌ الرجاء كتابة الغرض من الحجز.")
                else:
                    cur.execute(
                        """
                        SELECT COUNT(*) FROM bookings
                        WHERE room_id = %s AND booking_date = %s AND status IN ('Approved', 'Pending')
                        AND (%s < end_time AND %s > start_time)
                        """,
                        (q_room_id, search_date, q_start, q_end),
                    )
                    if cur.fetchone()[0] > 0:
                        st.error("❌ تعارض في الموعد! القاعة عليها حجز معتمد أو طلب معلق في هذه الفترة الزمنية.")
                    else:
                        q_status = "Approved" if user["role"] == "Admin" else "Pending"
                        cur.execute(
                            """
                            INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, attendees_count, purpose, status)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (user["id"], q_room_id, search_date, q_start, q_end, q_attendees, q_purpose.strip(), q_status),
                        )
                        conn.commit()
                        st.success(f"✅ تم تسجيل الطلب بحالة ({q_status}) وتحديث القوائم فوراً!")
                        st.rerun()


# --- 6. حجوزاتي ---
elif choice == "📋 حجوزاتي":
    st.header("📋 قائمة حجوزاتي")
    my_bookings = pd.read_sql(
        """
        SELECT b.booking_id AS رقم_الحجز, r.room_name AS القاعة, b.booking_date AS التاريخ,
               b.start_time AS البداية, b.end_time AS النهاية, b.purpose AS الغرض, b.status AS الحالة
        FROM bookings b JOIN rooms r ON b.room_id = r.room_id
        WHERE b.user_id = %s ORDER BY b.booking_date DESC
        """,
        conn,
        params=[user["id"]],
    )
    st.dataframe(my_bookings, use_container_width=True)

    cancel_id = st.number_input("أدخل رقم الحجز لإلغائه:", min_value=1, step=1)
    if st.button("إلغاء الحجز"):
        cur = conn.cursor()
        cur.execute(
            "UPDATE bookings SET status = 'Cancelled' WHERE booking_id = %s AND user_id = %s",
            (cancel_id, user["id"]),
        )
        conn.commit()
        st.warning("⚠️ تم إلغاء الحجز وتحديث الإتاحة.")
        st.rerun()

# --- 7. إدارة القاعات والمعامل (Admin) ---
elif choice == "⚙️ إدارة القاعات والمعامل":
    st.header("⚙️ إدارة القاعات والمعامل")

    all_rooms_df = pd.read_sql(
        """
        SELECT r.room_id,
               r.room_code AS الرمز,
               r.room_name AS القاعة,
               r.building AS المبنى,
               r.room_type AS النوع,
               r.capacity AS السعة,
               r.equipment AS التجهيزات,
               r.is_active,
               CASE WHEN r.is_active THEN 'نشطة' ELSE 'معطلة للصيانة' END AS حالة_القاعة,
               COUNT(b.booking_id) FILTER (WHERE b.status IN ('Approved', 'Pending')) AS الحجوزات_النشطة
        FROM rooms r
        LEFT JOIN bookings b ON r.room_id = b.room_id
        GROUP BY r.room_id
        ORDER BY r.room_code
        """,
        conn,
    )
    st.dataframe(all_rooms_df.drop(columns=["room_id", "is_active"]), use_container_width=True)

    st.divider()
    st.subheader("🔄 تفعيل أو تعطيل قاعة (نشطة / معطلة للصيانة)")
    if not all_rooms_df.empty:
        room_status_options = {
            f"{row['الرمز']} - {row['القاعة']} ({row['حالة_القاعة']})": (
                int(row["room_id"]),
                row["الرمز"],
                row["القاعة"],
                bool(row["is_active"]),
            )
            for _, row in all_rooms_df.iterrows()
        }
        chosen_room_label = st.selectbox("اختر القاعة:", list(room_status_options.keys()), key="toggle_room_select")
        sel_rid, sel_rcode, sel_rname, sel_is_active = room_status_options[chosen_room_label]

        if "confirm_toggle_room" not in st.session_state:
            st.session_state.confirm_toggle_room = None

        if sel_is_active:
            if st.button("🚫 تعطيل القاعة (تحويل إلى معطلة للصيانة)", key="btn_deactivate_room"):
                st.session_state.confirm_toggle_room = (sel_rid, False)
        else:
            if st.button("✅ تفعيل القاعة (إتاحتها للحجز)", key="btn_activate_room"):
                st.session_state.confirm_toggle_room = (sel_rid, True)

        pending_toggle = st.session_state.confirm_toggle_room
        if pending_toggle and pending_toggle[0] == sel_rid:
            target_state = pending_toggle[1]
            if target_state:
                st.info(f"هل أنت متأكد من تفعيل القاعة ({sel_rcode} - {sel_rname}) وإتاحتها للحجز للجميع؟")
            else:
                st.warning(f"هل أنت متأكد من تعطيل القاعة ({sel_rcode} - {sel_rname})؟ ستظهر للجميع كغير متاحة ولن يُسمح بالحجز عليها.")

            ty_col, tn_col = st.columns(2)
            if ty_col.button("نعم، متأكد", key=f"toggle_yes_{sel_rid}_{target_state}"):
                cur = conn.cursor()
                cur.execute("UPDATE rooms SET is_active = %s WHERE room_id = %s", (target_state, sel_rid))
                conn.commit()
                st.session_state.confirm_toggle_room = None
                st.success(f"تم تحديث حالة القاعة ({sel_rcode}) بنجاح.")
                st.rerun()
            if tn_col.button("تراجع", key=f"toggle_no_{sel_rid}_{target_state}"):
                st.session_state.confirm_toggle_room = None
                st.rerun()

    st.divider()
    st.subheader("➕ إضافة قاعة أو معمل جديد")
    with st.form("add_room"):
        r_code = st.text_input("رمز القاعة (مثال: D-105)")
        r_name = st.text_input("اسم القاعة أو المعمل")
        r_build = st.text_input("المبنى")
        r_type = st.selectbox("النوع", ["قاعة دراسية", "معمل حاسب", "قاعة اجتماعات"])
        r_cap = st.number_input("السعة الاستيعابية", min_value=1, value=30)
        r_eq = st.text_area("التجهيزات")
        if st.form_submit_button("حفظ القاعة"):
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO rooms (room_code, room_name, building, room_type, capacity, equipment) VALUES (%s,%s,%s,%s,%s,%s)",
                (r_code, r_name, r_build, r_type, r_cap, r_eq),
            )
            conn.commit()
            st.success("✅ تمت إضافة القاعة بنجاح!")
            st.rerun()


# --- 8. مراجعة الطلبات (Admin) ---
elif choice == "✅ مراجعة الطلبات":
    st.header("✅ مراجعة طلبات الحجز المعلقة")
    pending_df = pd.read_sql(
        """
        SELECT b.booking_id AS الرقم, u.full_name AS مقدم_الطلب, r.room_name AS القاعة,
               b.booking_date AS التاريخ, b.start_time AS البداية, b.end_time AS النهاية, b.attendees_count AS العدد
        FROM bookings b JOIN users u ON b.user_id = u.user_id JOIN rooms r ON b.room_id = r.room_id
        WHERE b.status = 'Pending'
        ORDER BY b.booking_date, b.start_time
        """,
        conn,
    )
    st.dataframe(pending_df, use_container_width=True)

    c1, c2, c3 = st.columns(3)
    b_id = int(c1.number_input("رقم الطلب:", min_value=1, step=1))

    if "confirm_reject_id" not in st.session_state:
        st.session_state.confirm_reject_id = None

    pending_ids = set(pending_df["الرقم"].astype(int).tolist()) if not pending_df.empty else set()

    if c2.button("اعتماد الطلب ✅"):
        if b_id not in pending_ids:
            st.error(f"الطلب رقم ({b_id}) غير موجود ضمن الطلبات المعلقة.")
        else:
            cur = conn.cursor()
            cur.execute("UPDATE bookings SET status = 'Approved' WHERE booking_id = %s", (b_id,))
            conn.commit()
            st.session_state.confirm_reject_id = None
            st.success(f"تم اعتماد الطلب رقم {b_id}.")
            st.rerun()

    if c3.button("رفض الطلب ❌"):
        if b_id not in pending_ids:
            st.error(f"الطلب رقم ({b_id}) غير موجود ضمن الطلبات المعلقة.")
        else:
            st.session_state.confirm_reject_id = b_id

    if st.session_state.confirm_reject_id == b_id:
        st.warning(f"هل أنت متأكد من رفض الطلب رقم ({b_id})؟")
        r_yes, r_no = st.columns(2)
        if r_yes.button("نعم، متأكد", key=f"reject_yes_{b_id}"):
            cur = conn.cursor()
            cur.execute("UPDATE bookings SET status = 'Rejected' WHERE booking_id = %s", (b_id,))
            conn.commit()
            st.session_state.confirm_reject_id = None
            st.warning(f"تم رفض الطلب رقم {b_id}.")
            st.rerun()
        if r_no.button("تراجع", key=f"reject_no_{b_id}"):
            st.session_state.confirm_reject_id = None
            st.rerun()

    st.divider()
    st.subheader("🗂️ جميع الحجوزات المسجلة (إلغاء فعلي وحذف)")
    all_bookings_df = pd.read_sql(
        """
        SELECT b.booking_id AS رقم_الحجز, u.full_name AS مقدم_الطلب, r.room_code AS رمز_القاعة,
               r.room_name AS القاعة, b.booking_date AS التاريخ, b.start_time AS البداية,
               b.end_time AS النهاية, b.attendees_count AS العدد, b.purpose AS الغرض, b.status AS الحالة
        FROM bookings b
        JOIN users u ON b.user_id = u.user_id
        JOIN rooms r ON b.room_id = r.room_id
        ORDER BY b.booking_date DESC, b.start_time
        """,
        conn,
    )
    st.dataframe(all_bookings_df, use_container_width=True)

    if not all_bookings_df.empty:
        booking_labels = {
            f"رقم {row['رقم_الحجز']} - {row['رمز_القاعة']} - {row['القاعة']} - {row['التاريخ']} ({str(row['البداية'])[:5]} إلى {str(row['النهاية'])[:5]}) - {row['الحالة']}": (
                int(row["رقم_الحجز"]),
                row["الحالة"],
            )
            for _, row in all_bookings_df.iterrows()
        }
        selected_booking = st.selectbox("اختر الحجز لإدارته:", list(booking_labels.keys()))
        target_id, target_status = booking_labels[selected_booking]

        if "confirm_report_action" not in st.session_state:
            st.session_state.confirm_report_action = None

        d_col1, d_col2 = st.columns(2)
        if target_status in ("Approved", "Pending"):
            if d_col1.button("🚫 إلغاء الحجز فعلياً (إتاحة القاعة)", key="cancel_from_reports"):
                st.session_state.confirm_report_action = ("cancel", target_id)
        else:
            d_col1.info(f"الحجز حالته الحالية ({target_status}) ولا يحتاج إلغاء.")
            if st.session_state.confirm_report_action == ("cancel", target_id):
                st.session_state.confirm_report_action = None

        if d_col2.button("🗑️ حذف الحجز نهائياً", key="delete_from_reports"):
            st.session_state.confirm_report_action = ("delete", target_id)

        pending_action = st.session_state.confirm_report_action
        if pending_action and pending_action[1] == target_id:
            action_type, action_id = pending_action
            if action_type == "cancel":
                st.warning(f"هل أنت متأكد من إلغاء الحجز رقم ({action_id}) فعلياً وإتاحة القاعة؟")
            else:
                st.error(f"هل أنت متأكد من حذف الحجز رقم ({action_id}) نهائياً من قاعدة البيانات؟ لا يمكن التراجع عن الحذف.")

            y_col, n_col = st.columns(2)
            if y_col.button("نعم، متأكد", key=f"report_yes_{action_type}_{action_id}"):
                cur = conn.cursor()
                if action_type == "cancel":
                    cur.execute("UPDATE bookings SET status = 'Cancelled' WHERE booking_id = %s", (action_id,))
                else:
                    cur.execute("DELETE FROM bookings WHERE booking_id = %s", (action_id,))
                conn.commit()
                st.session_state.confirm_report_action = None
                st.rerun()
            if n_col.button("تراجع", key=f"report_no_{action_type}_{action_id}"):
                st.session_state.confirm_report_action = None
                st.rerun()

# --- 9. إدارة المستخدمين والصلاحيات (Admin) ---
elif choice == "👥 إدارة المستخدمين":
    st.header("👥 إدارة المستخدمين والصلاحيات")

    users_df = pd.read_sql(
        """
        SELECT user_id AS الرقم,
               full_name AS الاسم_الكامل,
               username AS اسم_المستخدم,
               role AS الصلاحية
        FROM users
        ORDER BY user_id
        """,
        conn,
    )
    st.dataframe(users_df, use_container_width=True)

    st.divider()
    st.subheader("➕ إضافة مستخدم جديد")
    with st.form("add_user_form"):
        u_col1, u_col2 = st.columns(2)
        new_full_name = u_col1.text_input("الاسم الكامل:")
        new_username = u_col2.text_input("اسم المستخدم / الرقم الوظيفي:")
        u_col3, u_col4 = st.columns(2)
        new_password = u_col3.text_input("كلمة المرور:", type="password")
        new_role = u_col4.selectbox("الصلاحية:", ["Faculty", "Staff", "Admin"])
        if st.form_submit_button("حفظ المستخدم"):
            if not new_full_name.strip() or not new_username.strip() or not new_password.strip():
                st.error("❌ الرجاء تعبئة الاسم الكامل واسم المستخدم وكلمة المرور.")
            else:
                try:
                    cur = conn.cursor()
                    cur.execute(
                        "INSERT INTO users (full_name, username, password, role) VALUES (%s, %s, %s, %s)",
                        (new_full_name.strip(), new_username.strip(), new_password.strip(), new_role),
                    )
                    conn.commit()
                    st.success(f"✅ تمت إضافة المستخدم ({new_full_name.strip()}) بصلاحية ({new_role}).")
                    st.rerun()
                except psycopg2.errors.UniqueViolation:
                    conn.rollback()
                    st.error("❌ اسم المستخدم مسجل مسبقاً، اختر اسماً مختلفاً.")

    st.divider()
    st.subheader("🔄 تعديل الاسم أو الصلاحية أو حذف مستخدم")
    if not users_df.empty:
        user_options = {
            f"رقم {row['الرقم']} - {row['الاسم_الكامل']} ({row['اسم_المستخدم']}) - {row['الصلاحية']}": (
                int(row["الرقم"]),
                row["الاسم_الكامل"],
                row["الصلاحية"],
            )
            for _, row in users_df.iterrows()
        }
        chosen_user_label = st.selectbox("اختر المستخدم:", list(user_options.keys()))
        sel_uid, sel_name, sel_role = user_options[chosen_user_label]

        roles_list = ["Admin", "Faculty", "Staff"]
        edit_col1, edit_col2 = st.columns(2)
        updated_name = edit_col1.text_input(
            "الاسم الكامل الجديد:",
            value=sel_name,
            key=f"edit_user_name_{sel_uid}",
        )
        updated_role = edit_col2.selectbox(
            "الصلاحية الجديدة:",
            roles_list,
            index=roles_list.index(sel_role),
            key=f"edit_user_role_{sel_uid}",
        )

        if "confirm_delete_user_id" not in st.session_state:
            st.session_state.confirm_delete_user_id = None

        act_col1, act_col2 = st.columns(2)
        if act_col1.button("💾 حفظ التعديلات"):
            clean_name = updated_name.strip()
            if not clean_name:
                st.error("❌ لا يمكن ترك الاسم الكامل فارغاً.")
            elif sel_uid == user["id"] and updated_role != "Admin":
                st.error("❌ لا يمكنك إزالة صلاحية Admin عن حسابك الحالي أثناء تسجيل الدخول.")
            else:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE users SET full_name = %s, role = %s WHERE user_id = %s",
                    (clean_name, updated_role, sel_uid),
                )
                conn.commit()
                if sel_uid == user["id"]:
                    st.session_state.user["name"] = clean_name
                st.success(f"✅ تم تحديث بيانات ({clean_name}) بنجاح.")
                st.rerun()

        if act_col2.button("🗑️ حذف المستخدم"):
            if sel_uid == user["id"]:
                st.error("❌ لا يمكنك حذف حسابك الحالي أثناء تسجيل الدخول.")
            else:
                st.session_state.confirm_delete_user_id = sel_uid

        if st.session_state.confirm_delete_user_id == sel_uid:
            st.error(f"هل أنت متأكد من حذف المستخدم ({sel_name})؟ سيُحذف معه أي حجوزات مرتبطة بحسابه.")
            uy_col, un_col = st.columns(2)
            if uy_col.button("نعم، متأكد", key=f"del_user_yes_{sel_uid}"):
                cur = conn.cursor()
                cur.execute("DELETE FROM users WHERE user_id = %s", (sel_uid,))
                conn.commit()
                st.session_state.confirm_delete_user_id = None
                st.success(f"تم حذف المستخدم ({sel_name}) بنجاح.")
                st.rerun()
            if un_col.button("تراجع", key=f"del_user_no_{sel_uid}"):
                st.session_state.confirm_delete_user_id = None
                st.rerun()

conn.close()

