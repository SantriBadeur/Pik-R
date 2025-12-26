from flask import Flask, render_template, request, redirect, url_for, session, flash
from modules.auth import login_required, authenticate_user, register_user
from modules.counseling import create_booking, get_user_sessions
from modules.education import load_articles, get_article_by_id
from modules.forum import load_posts, add_post, add_comment
from modules.chat import send_message, get_chat_history
import json
import os
from datetime import datetime
from functools import wraps

app = Flask(__name__)
app.secret_key = 'pikr_tazkia_secret_key' # Ganti dengan key yang lebih aman

# --- DATA ACCESS LAYER (DAL) ---
DB_PATH = 'database/'

def load_data(filename):
    """Fungsi untuk membaca data dari file JSON."""
    try:
        with open(os.path.join(DB_PATH, filename), 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        return []

def save_data(filename, data):
    """Fungsi untuk menyimpan data ke file JSON."""
    with open(os.path.join(DB_PATH, filename), 'w') as f:
        json.dump(data, f, indent=4)

# --- BUSINESS LOGIC LAYER (Service Layer) ---
def validate_age(birth_date_str):
    """Logika Bisnis: Validasi Usia Remaja (10-24 Tahun) sesuai proposal."""
    birth_date = datetime.strptime(birth_date_str, '%Y-%m-%d')
    today = datetime.today()
    age = today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))
    return 10 <= age <= 24

def login_required(f):
    """Middleware untuk proteksi route."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash("Silakan login terlebih dahulu", "warning")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# --- PRESENTATION LAYER (Controller/Routes) ---

@app.route('/')
def index():
    """Halaman Utama / Landing Page."""
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        birth_date = request.form['birth_date']
        role = request.form['role']  # 'anggota_remaja', 'konselor', atau 'admin'

        if not validate_age(birth_date):
            flash("Pendaftaran Gagal: Usia harus antara 10-24 tahun.", "danger")
            return redirect(url_for('register'))

        # Load data (Sekarang data berupa dictionary/objek)
        all_users = load_data('users.json')
        if not all_users:
            all_users = {"admin": [], "anggota_remaja": [], "konselor": []}

        # Cek apakah username sudah ada di kategori manapun
        for r in all_users:
            if any(u['username'] == username for u in all_users[r]):
                flash("Username sudah digunakan!", "danger")
                return redirect(url_for('register'))

        # Buat ID otomatis berdasarkan jumlah user di kategori tersebut
        new_id = len(all_users[role]) + 1

        new_user = {
            "id": new_id,
            "username": username,
            "password": password,
            "birth_date": birth_date
        }

        # Masukkan ke kategori yang sesuai
        all_users[role].append(new_user)
        save_data('users.json', all_users)
        
        flash(f"Registrasi sebagai {role} berhasil!", "success")
        return redirect(url_for('login'))

    return render_template('register.html')

def authenticate_user(username, password):
    # Load data dari users.json yang strukturnya sudah dikelompokkan
    users_data = load_data('users.json') 
    
    # users_data sekarang berbentuk: {"admin": [...], "konselor": [...], ...}
    # Kita loop setiap KEY (role) dan VALUE (daftar user-nya)
    for role, user_list in users_data.items():
        # Pastikan user_list adalah benar-benar daftar (list)
        if isinstance(user_list, list):
            for user in user_list:
                # user di sini harusnya sudah berupa dictionary
                if user['username'] == username and user['password'] == password:
                    # Tambahkan info role ke objek user agar session bisa menyimpannya
                    user['role'] = role
                    return user
    return None

@app.route('/forum', methods=['GET', 'POST'])
@login_required
def forum():
    if request.method == 'POST':
        content = request.form.get('content')
        add_post(session['username'], content, session['role'])
        return redirect(url_for('forum'))
    posts = load_posts()
    return render_template('forum.html', posts=posts)

@app.route('/forum/comment/<int:post_id>', methods=['POST'])
@login_required
def comment(post_id):
    text = request.form.get('comment')
    add_comment(post_id, session['username'], text)
    return redirect(url_for('forum'))

# Cari bagian ini di app.py dan ubah menjadi:
@app.route('/konseling', methods=['GET', 'POST']) # Tambahkan methods=['GET', 'POST']
@login_required
def counseling():
    if request.method == 'POST':
        # Ambil data dari form
        counselor_name = request.form.get('counselor_name') # Pastikan name di HTML cocok
        topic = request.form.get('topic')
        date = request.form.get('date')
        time = request.form.get('time')
        
        # Load data sesi yang ada
        sessions = load_data('sessions.json')
        
        # Buat ID baru
        new_id = max([s.get('id', 0) for s in sessions], default=0) + 1
        
        # Buat entri baru
        new_session = {
            "id": new_id,
            "session_id": new_id, # Untuk konsistensi dengan route lain
            "member_name": session.get('username'),
            "counselor_name": counselor_name,
            "topic": topic,
            "date": date,
            "time": time,
            "status": "pending"
        }
        
        sessions.append(new_session)
        save_data('sessions.json', sessions)
        flash("Permintaan konseling berhasil dikirim!", "success")
        return redirect(url_for('counseling'))

    # Bagian GET (menampilkan halaman)
    sessions = load_data('sessions.json')
    if session.get('role') == 'admin_pikr':
        user_sessions = sessions
    else:
        user_sessions = [s for s in sessions if s.get('member_name') == session.get('username') or s.get('counselor_name') == session.get('username')]
    
    return render_template('counseling.html', sessions=user_sessions)

@app.route('/approve_session/<int:session_id>')
@login_required
def approve_session(session_id):
    # Pastikan konselor yang login atau admin
    if session.get('role') not in ['konselor', 'admin_pikr']:
        flash("Akses ditolak", "danger")
        return redirect(url_for('counseling'))
        
    sessions = load_data('sessions.json')
    for s in sessions:
        # Cek ke dua kemungkinan key ID
        if s.get('id') == session_id or s.get('session_id') == session_id:
            s['status'] = 'APPROVED' # Gunakan uppercase agar seragam
            break
            
    save_data('sessions.json', sessions)
    flash("Sesi disetujui!", "success")
    return redirect(url_for('counseling'))

@app.route('/reject_session/<int:session_id>')
@login_required
def reject_session(session_id):
    if session.get('role') not in ['konselor', 'admin_pikr']:
        flash("Akses ditolak", "danger")
        return redirect(url_for('counseling'))
        
    sessions = load_data('sessions.json')
    for s in sessions:
        if s.get('id') == session_id or s.get('session_id') == session_id:
            s['status'] = 'REJECTED'
            break
            
    save_data('sessions.json', sessions)
    flash("Sesi ditolak!", "warning")
    return redirect(url_for('counseling'))

# Tambahan: Perbaikan Edit Session agar Admin bisa ganti Status
@app.route('/edit_session/<int:session_id>', methods=['POST'])
@login_required
def edit_session(session_id):
    if session.get('role') != 'admin_pikr':
        return "Akses ditolak", 403
        
    sessions = load_data('sessions.json')
    for s in sessions:
        if s.get('id') == session_id or s.get('session_id') == session_id:
            s['topic'] = request.form.get('topic')
            s['date'] = request.form.get('date')
            s['time'] = request.form.get('time')
            s['status'] = request.form.get('status').upper() # Ambil status dari modal
            break
            
    save_data('sessions.json', sessions)
    flash("Data berhasil diupdate!", "success")
    return redirect(url_for('counseling'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = authenticate_user(request.form['username'], request.form['password'])
        if user:
            session['user_id'] = user['id']
            session['role'] = user['role']
            session['username'] = user['username']
            return redirect(url_for('dashboard'))
        flash("Login gagal!", "danger")
    return render_template('login.html')

@app.route('/dashboard')
@login_required
def dashboard():
    all_users = load_data('users.json')
    chats = load_data('chats.json')
    sessions = load_data('sessions.json') # Load sessions untuk statistik konseling
    articles = load_data('education.json') # Load artikel untuk statistik edukasi
    
    my_username = session['username']
    
    # --- LOGIKA HITUNG STATISTIK (UNTUK ADMIN) ---
    # Menghitung total seluruh user dari semua kategori (admin, konselor, anggota)
    total_users = 0
    total_konselor = 0
    total_remaja = 0
    if isinstance(all_users, dict):
        for role_name, user_list in all_users.items():
            total_users += len(user_list)
            if role_name == 'konselor':
                total_konselor = len(user_list)
            elif role_name == 'anggota_remaja':
                total_remaja = len(user_list)


    # Menghitung konseling berjalan (status PENDING atau APPROVED)
    
    # Menghitung total materi edukasi
    total_articles = len(articles)

    # --- LOGIKA CHAT PARTNER (UNTUK KONSELOR) ---
    chat_partners = set()
    for c in chats:
        if c.get('receiver') == my_username:
            chat_partners.add(c.get('sender'))
        elif c.get('sender') == my_username:
            chat_partners.add(c.get('receiver'))

    # Hitung status
    pending_count = len([s for s in sessions if s.get('status', '').lower() == 'pending'])
    approved_count = len([s for s in sessions if s.get('status', '').lower() == 'approved'])
    rejected_count = len([s for s in sessions if s.get('status', '').lower() == 'rejected'])
    
    # Data ini yang akan dibaca oleh JavaScript
    chart_data = [pending_count, approved_count, rejected_count]

    return render_template('dashboard.html', 
                           role=session['role'], 
                           chart_data=chart_data,
                           total_users=total_users,
                           total_remaja=total_remaja,
                           total_running_sessions=approved_count,
                           total_konselor=total_konselor,
                           total_articles=total_articles,
                           konselor_data=all_users.get('konselor', []),
                           chat_partners=list(chat_partners))

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.route('/edukasi')
@login_required
def education():
    # Menampilkan semua daftar artikel
    articles = load_articles()
    return render_template('education.html', articles=articles)

@app.route('/edukasi/<int:article_id>')
@login_required
def education_detail(article_id):
    # Menampilkan isi lengkap satu artikel
    article = get_article_by_id(article_id)
    if article:
        return render_template('education_detail.html', article=article)
    flash("Artikel tidak ditemukan", "warning")
    return redirect(url_for('education'))


@app.route('/jadwal-konseling')
@login_required
def counseling_schedule():
    # Load data sesi
    all_sessions = load_data('sessions.json')
    
    # Filter: Jika dia anggota, hanya lihat jadwal miliknya
    if session['role'] == 'anggota_remaja':
        user_sessions = [s for s in all_sessions if s['member_id'] == session['user_id']]
    else:
        user_sessions = all_sessions # Admin/Konselor bisa lihat semua
        
    return render_template('schedule.html', sessions=user_sessions)

@app.route('/chat/<string:receiver_username>', methods=['GET', 'POST'])
@login_required
def chat(receiver_username):
    if request.method == 'POST':
        message = request.form.get('message')
        if message:
            # Kirim pesan menggunakan username pengirim dan penerima
            send_message(session['username'], receiver_username, message)
        return redirect(url_for('chat', receiver_username=receiver_username))
    
    # Ambil riwayat chat berdasarkan username
    history = get_chat_history(session['username'], receiver_username)
    return render_template('chat.html', 
                           receiver_username=receiver_username, 
                           history=history)

# Route untuk Konselor menambah artikel
@app.route('/add_article', methods=['POST'])
@login_required
def add_article():
    if session['role'] != 'konselor':
        return redirect(url_for('education'))
    
    title = request.form.get('title')
    content = request.form.get('content')
    
    # Load data lama
    with open('database/education.json', 'r') as f:
        articles = json.load(f)
    
    # Tambah artikel baru
    new_article = {
        "id": len(articles) + 1,
        "title": title,
        "content": content,
        "author": session['username'],
        "author_id": session['user_id'],
        "comments": []
    }
    articles.append(new_article)
    
    with open('database/education.json', 'w') as f:
        json.dump(articles, f, indent=4)
    
    return redirect(url_for('education'))

# Route untuk Remaja memberi komentar & rating
@app.route('/add_comment/<int:article_id>', methods=['POST'])
@login_required
def add_comment(article_id):
    comment_text = request.form.get('comment')
    rating = request.form.get('rating')

    with open('database/education.json', 'r') as f:
        articles = json.load(f)

    for article in articles:
        if article['id'] == article_id:
            article['comments'].append({
                "user": session['username'],
                "text": comment_text,
                "rating": int(rating)
            })
            break

    with open('database/education.json', 'w') as f:
        json.dump(articles, f, indent=4)

    return redirect(url_for('education'))

@app.route('/events')
def events():
    try:
        with open('database/events.json', 'r') as f:
            all_events = json.load(f)
    except FileNotFoundError:
        all_events = []
    return render_template('events.html', events=all_events)

# Route untuk Konselor menambah Event
# --- TEMPEL DI SINI (Area Admin) ---

@app.route('/admin/events/add', methods=['POST'])
@login_required
def add_event():
    if session.get('role') != 'admin_pikr':
        # Beri akses juga ke konselor jika diperlukan
        if session.get('role') != 'konselor':
            return redirect(url_for('events'))
    
    title = request.form.get('title')
    description = request.form.get('description')
    date = request.form.get('date')
    time = request.form.get('time')

    events = load_data('events.json')
    # Mencari ID terbesar agar ID baru tidak bentrok
    new_id = max([e['id'] for e in events], default=0) + 1
    
    new_entry = {
        "id": new_id,
        "title": title,
        "description": description,
        "date": date,
        "time": time,
        "participants": []
    }
    
    events.append(new_entry)
    save_data('events.json', events)
    flash('Kegiatan berhasil ditambahkan!', 'success')
    return redirect(url_for('events'))

@app.route('/admin/events/delete/<int:event_id>')
@login_required
def delete_event(event_id):
    if session.get('role') != 'admin_pikr':
        return redirect(url_for('events'))
        
    events = load_data('events.json')
    events = [e for e in events if e['id'] != event_id]
    save_data('events.json', events)
    
    flash('Kegiatan berhasil dihapus!', 'danger')
    return redirect(url_for('events'))

# Fungsi Edit Event
@app.route('/admin/events/edit/<int:event_id>', methods=['POST'])
@login_required
def edit_event(event_id):
    if session.get('role') != 'admin_pikr':
        return redirect(url_for('events'))
        
    events = load_data('events.json')
    for e in events:
        if e['id'] == event_id:
            e['title'] = request.form.get('title')
            e['description'] = request.form.get('description')
            e['date'] = request.form.get('date')
            e['time'] = request.form.get('time')
            break
            
    save_data('events.json', events)
    flash('Kegiatan berhasil diperbarui!', 'success')
    return redirect(url_for('events'))

# Route untuk Remaja mendaftar Event
@app.route('/join_event/<int:event_id>')
def join_event(event_id):
    if session.get('role') != 'anggota_remaja':
        return redirect(url_for('events'))
        
    with open('database/events.json', 'r+') as f:
        data = json.load(f)
        for event in data:
            if event['id'] == event_id:
                if session['username'] not in event['participants']:
                    event['participants'].append(session['username'])
                break
        f.seek(0)
        f.truncate()
        json.dump(data, f, indent=4)
        
    return redirect(url_for('events'))

# DASHBOARD ADMIN: Kelola User
@app.route('/admin/users', methods=['GET', 'POST'])
@login_required
def admin_users():
    if session.get('role') != 'admin_pikr':
        return redirect(url_for('dashboard'))

    # Gunakan load_data yang sudah Anda buat di atas, jangan open manual lagi
    data_json = load_data('users.json') 

    if request.method == 'POST':
        new_username = request.form.get('username')
        new_password = request.form.get('password')
        new_role = request.form.get('role')
        birth_date = request.form.get('birth_date', '2005-01-01')

        # Mencari ID baru di dalam kategori role yang dipilih
        role_list = data_json.get(new_role, [])
        new_id = max([u['id'] for u in role_list], default=0) + 1
        
        new_user = {
            "id": new_id,
            "username": new_username,
            "password": new_password,
            "birth_date": birth_date
        }

        data_json[new_role].append(new_user)
        save_data('users.json', data_json) # Gunakan save_data global
        return redirect(url_for('admin_users'))

    # Gabungkan untuk tampilan tabel
    all_users = []
    for role, user_list in data_json.items():
        if isinstance(user_list, list): # Pastikan datanya list
            for user in user_list:
                u = user.copy()
                u['role'] = role
                all_users.append(u)

    return render_template('admin_users.html', users=all_users)

# Route untuk menambah edukasi baru
@app.route('/admin/education/add', methods=['POST'])
@login_required
def add_education():
    if session.get('role') != 'admin_pikr':
        return redirect(url_for('education'))
    
    title = request.form.get('title')
    author = request.form.get('author') # MENGAMBIL DATA PENULIS DARI FORM
    content = request.form.get('content')

    articles = load_data('education.json')
    new_id = max([a['id'] for a in articles], default=0) + 1
    
    new_entry = {
        "id": new_id,
        "title": title,
        "author": author, # MENYIMPAN NAMA PENULIS
        "content": content,
        "comments": []
    }
    
    articles.append(new_entry)
    save_data('education.json', articles)
    flash('Materi edukasi berhasil ditambahkan!', 'success')
    return redirect(url_for('education'))

# Route untuk menambah event baru


# Route untuk menghapus edukasi
@app.route('/admin/education/delete/<int:edu_id>')
@login_required
def delete_education(edu_id):
    if session.get('role') != 'admin_pikr':
        return redirect(url_for('education'))
        
    educations = load_data('education.json')
    educations = [e for e in educations if e['id'] != edu_id]
    save_data('education.json', educations)
    
    flash('Edukasi berhasil dihapus!', 'danger')
    return redirect(url_for('education'))

@app.route('/admin/education/delete_comment/<int:article_id>/<int:comment_index>')
@login_required
def delete_comment(article_id, comment_index):
    if session.get('role') != 'admin_pikr':
        return redirect(url_for('education'))
    
    articles = load_data('education.json')
    for art in articles:
        if art['id'] == article_id:
            if 0 <= comment_index < len(art['comments']):
                art['comments'].pop(comment_index)
                break
    
    save_data('education.json', articles)
    flash('Ulasan berhasil dihapus!', 'info')
    return redirect(url_for('education'))


# Route untuk menghapus postingan (Admin Only)
# Route untuk Hapus Postingan
# --- PERBAIKAN FUNGSI HAPUS ---
@app.route('/delete_post/<post_id>')
@login_required
def delete_post(post_id):
    posts = load_data('forum.json')
    # Filter posts: simpan semua post KECUALI yang id-nya cocok dengan post_id
    # Kita pastikan pembandingan id dilakukan dengan string/int yang sama
    new_posts = [p for p in posts if str(p['id']) != str(post_id)]
    
    save_data('forum.json', new_posts)
    flash('Postingan berhasil dihapus!', 'success')
    return redirect(url_for('forum'))

# --- ROUTE UNTUK EDIT ---
@app.route('/edit_post/<post_id>', methods=['POST'])
@login_required
def edit_post(post_id):
    posts = load_data('forum.json')
    new_content = request.form.get('content')
    
    for post in posts:
        if str(post['id']) == str(post_id):
            post['content'] = new_content
            break
            
    save_data('forum.json', posts)
    flash('Postingan berhasil diperbarui!', 'success')
    return redirect(url_for('forum'))

# AKSI ADMIN: Hapus User
@app.route('/admin/delete_user/<role>/<int:user_id>') # Tambahkan role dan ID
@login_required
def delete_user(role, user_id):
    if session.get('role') != 'admin_pikr':
        return redirect(url_for('dashboard'))
        
    data_json = load_data('users.json')
    
    # Hapus user berdasarkan ID di dalam kategorinya
    if role in data_json:
        data_json[role] = [u for u in data_json[role] if u['id'] != user_id]
        save_data('users.json', data_json)
        flash(f"User berhasil dihapus!", "danger")
        
    return redirect(url_for('admin_users'))




if __name__ == '__main__':
    # Memastikan folder dan file database dasar ada
    if not os.path.exists(DB_PATH):
        os.makedirs(DB_PATH)
    
    # Pastikan file json minimal berisi list kosong [] agar tidak error saat di-load
    for db_file in ['users.json', 'chats.json', 'education.json', 'events.json', 'sessions.json']:
        file_path = os.path.join(DB_PATH, db_file)
        if not os.path.exists(file_path):
            with open(file_path, 'w') as f:
                json.dump([], f)

    app.run(debug=True)