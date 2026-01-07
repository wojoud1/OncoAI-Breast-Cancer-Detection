import os
import mysql.connector
from mysql.connector import Error
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from functools import wraps
from werkzeug.utils import secure_filename
from flask_bcrypt import Bcrypt
from inference_sdk import InferenceHTTPClient
from PIL import Image, ImageDraw, ImageFont  # <-- Import Pillow for drawing
import secrets

app = Flask(__name__)
bcrypt = Bcrypt(app)

# --- Configuration ---
app.config['SECRET_KEY'] = secrets.token_hex(32)

DB_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': '',
    'database': 'oncoai_db'
}


app.config['ROBOFLOW_API_KEY'] = 'xhU3dkjjLmxppLztkJTx'
app.config['ROBOFLOW_API_URL'] = 'https://serverless.roboflow.com'
app.config['ROBOFLOW_MODEL_ID'] = 'breast-cancer-model/5'

UPLOAD_FOLDER = 'static/uploads'
ANNOTATED_FOLDER = 'static/uploads/annotated'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['ANNOTATED_FOLDER'] = ANNOTATED_FOLDER


if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)
if not os.path.exists(ANNOTATED_FOLDER):
    os.makedirs(ANNOTATED_FOLDER)

try:
    # Initialize the new HTTP Client
    CLIENT = InferenceHTTPClient(
        api_url=app.config['ROBOFLOW_API_URL'],
        api_key=app.config['ROBOFLOW_API_KEY']
    )
    print("Roboflow InferenceHTTPClient initialized.")
except Exception as e:
    print(f"!!! CRITICAL: Failed to initialize Roboflow client: {e}")
    CLIENT = None


def allowed_file(filename):
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# --- FUNCTION: Draw Bounding Boxes ---
def draw_annotations(original_path, annotated_path, predictions):

    try:

        with Image.open(original_path).convert("RGB") as image:
            draw = ImageDraw.Draw(image)

            try:
                font = ImageFont.truetype("arial.ttf", 40)
            except IOError:
                font = ImageFont.load_default()

            for pred in predictions:
                x, y, w, h = pred['x'], pred['y'], pred['width'], pred['height']

                # Calculate coordinates for PIL (top-left, bottom-right)
                x_min = x - w / 2
                y_min = y - h / 2
                x_max = x + w / 2
                y_max = y + h / 2

                class_name = pred['class']
                confidence = pred['confidence']

                # --- MODIFIED COLORS ---
                if class_name.lower() == "cancer":
                    color = "#E11D48"
                elif class_name.lower() == "benign":
                    color = "#22C55E"
                else:
                    color = "#6B7280"

                # Draw the bounding box
                draw.rectangle([x_min, y_min, x_max, y_max], outline=color, width=10)

                # Draw the label
                label = f"{class_name} ({confidence * 100:.1f}%)"
                draw.text((x_min, y_min - 45), label, fill=color, font=font)

            # Save the annotated image
            image.save(annotated_path)

    except Exception as e:
        print(f"Error drawing annotations: {e}")


# --- Database Connection Helper ---
def get_db_connection():
    """Establishes a connection to the database."""
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        if conn.is_connected():
            return conn
    except Error as e:
        print(f"Error connecting to MySQL database: {e}")
        flash(f"Database connection error: {e}", "danger")
    return None


def login_required(role=None):

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'logged_in' not in session:
                flash('Please log in to access this page.', 'warning')
                return redirect(url_for('login'))
            if role and session.get('role') != role:
                flash(f'You must be a {role} to access this page.', 'danger')
                return redirect(url_for('index'))
            return f(*args, **kwargs)

        return decorated_function

    return decorator


# --- Main Routes ---
@app.route('/')
def index():
    return render_template('index.html')


@app.route('/about')
def about():
    return render_template('about.html')


# --- Authentication Routes ---
@app.route('/register')
def register():
    return render_template('register.html')


@app.route('/register/patient', methods=['GET', 'POST'])
def register_patient():
    if request.method == 'POST':
        # Get form data
        name = request.form['name']
        email = request.form['email']
        phone = request.form.get('phone')
        address = request.form.get('address')
        age = request.form.get('age')
        gender = request.form.get('gender')
        password = request.form['password']

        hashed_password = bcrypt.generate_password_hash(password).decode('utf-8')

        db_connection = get_db_connection()
        if not db_connection:
            return redirect(url_for('register_patient'))  # Flash message already set

        try:
            cursor = db_connection.cursor()
            cursor.execute("SELECT * FROM patients WHERE email = %s", (email,))
            if cursor.fetchone():
                flash('Email already registered. Please log in.', 'warning')
                return redirect(url_for('login'))

            # Insert new patient
            sql = """
                INSERT INTO patients (name, email, phone, address, age, gender, password) 
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (name, email, phone, address, age, gender, hashed_password))
            db_connection.commit()

            flash('Patient account created successfully! Please log in.', 'success')
            return redirect(url_for('login'))

        except Error as e:
            flash(f'An error occurred: {e}', 'danger')
        finally:
            cursor.close()
            db_connection.close()

    return render_template('register-patient.html')


@app.route('/register/doctor', methods=['GET', 'POST'])
def register_doctor():
    if request.method == 'POST':
        # Get form data
        name = request.form['name']
        email = request.form['email']
        phone = request.form.get('phone')
        specialization = request.form.get('specialization')
        password = request.form['password']

        hashed_password = bcrypt.generate_password_hash(password).decode('utf-8')

        db_connection = get_db_connection()
        if not db_connection:
            return redirect(url_for('register_doctor'))

        try:
            cursor = db_connection.cursor()

            cursor.execute("SELECT * FROM doctors WHERE email = %s", (email,))
            if cursor.fetchone():
                flash('Email already registered. Please log in.', 'warning')
                return redirect(url_for('login'))

            # Insert new doctor
            sql = """
                INSERT INTO doctors (name, email, phone, specialization, password) 
                VALUES (%s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (name, email, phone, specialization, hashed_password))
            db_connection.commit()

            flash('Doctor account created successfully! Please log in.', 'success')
            return redirect(url_for('login'))

        except Error as e:
            flash(f'An error occurred: {e}', 'danger')
        finally:
            cursor.close()
            db_connection.close()

    return render_template('register-doctor.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        db_connection = get_db_connection()
        if not db_connection:
            return redirect(url_for('login'))

        try:
            cursor = db_connection.cursor(dictionary=True)

            cursor.execute("SELECT * FROM patients WHERE email = %s", (email,))
            user = cursor.fetchone()
            role = 'patient'

            # If not patient, try doctors
            if not user:
                cursor.execute("SELECT * FROM doctors WHERE email = %s", (email,))
                user = cursor.fetchone()
                role = 'doctor'

            # Check the password
            if user and bcrypt.check_password_hash(user['password'], password):
                # Set session variables
                session['logged_in'] = True
                session['role'] = role
                session['name'] = user['name']

                # Store the correct ID based on role
                if role == 'patient':
                    session['user_id'] = user['patient_id']
                elif role == 'doctor':
                    session['user_id'] = user['doctor_id']


                flash(f'Welcome back, {user["name"]}!', 'success')

                if role == 'doctor':
                    return redirect(url_for('upload_image'))
                else:
                    return redirect(url_for('patient_dashboard'))
            else:
                flash('Login failed. Please check your email and password.', 'danger')

        except Error as e:
            flash(f'An error occurred: {e}', 'danger')
        finally:
            cursor.close()
            db_connection.close()

    return render_template('login.html')


@app.route('/logout')
@login_required()
def logout():
    session.clear()
    flash('You have been logged out.', 'success')
    return redirect(url_for('login'))


# --- Doctor-Specific Routes ---
@app.route('/upload')
@login_required(role='doctor')
def upload_image():
    patients = []
    db_connection = get_db_connection()
    if not db_connection:
        return render_template('upload.html', patients=patients)  # Page will show error

    try:
        cursor = db_connection.cursor()
        # Fetch all patients to populate the dropdown
        cursor.execute("SELECT patient_id, name FROM patients")
        patients = cursor.fetchall()
    except Error as e:
        flash(f'Could not load patient list: {e}', 'danger')
    finally:
        cursor.close()
        db_connection.close()

    return render_template('upload.html', patients=patients)


@app.route('/analyze', methods=['POST'])
@login_required(role='doctor')
def analyze_image():
    if CLIENT is None:
        print("Error: Roboflow client is not initialized.")
        return jsonify({'error': 'Analysis service is not available. Please check server logs.'}), 503
    if 'image' not in request.files:
        return jsonify({'error': 'No image file provided'}), 400

    file = request.files['image']
    patient_id = request.form.get('patient_id')
    # doctor_id = session.get('user_id') # We will pass this to the save route

    if file.filename == '':
        return jsonify({'error': 'No image selected'}), 400
    if not patient_id:
        return jsonify({'error': 'No patient selected'}), 400
    if not allowed_file(file.filename):
        return jsonify({'error': 'Invalid file type. Allowed: png, jpg, jpeg'}), 400

    # Save the original file
    filename = secure_filename(file.filename)
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)

    try:
        # 1. Get JSON result from Roboflow
        result = CLIENT.infer(filepath, model_id=app.config['ROBOFLOW_MODEL_ID'])
        roboflow_json = result
        predictions = roboflow_json.get('predictions', [])

        # 2. Create annotated image
        base_filename, ext = os.path.splitext(filename)
        annotated_filename = f"{base_filename}_annotated.jpg"  # Always save as JPG
        annotated_filepath = os.path.join(app.config['ANNOTATED_FOLDER'], annotated_filename)
        annotated_image_url = url_for('static', filename=f'uploads/annotated/{annotated_filename}')

        # Call the helper function to draw and save the image
        draw_annotations(filepath, annotated_filepath, predictions)

        # 3. Return JSON *and* the URL to the new image
        return jsonify({
            'roboflow_result': roboflow_json,
            'patient_id': patient_id,
            'filename': filename,  # Original filename (for DB)
            'annotated_image_url': annotated_image_url  # New annotated image URL (for display)
        })

    except Exception as e:
        print(f"Roboflow SDK error: {e}")
        return jsonify({'error': f'Roboflow SDK error: {str(e)}'}), 500


# --- NEW ROUTE TO SAVE THE CONFIRMED ANALYSIS ---
@app.route('/save_result', methods=['POST'])
@login_required(role='doctor')
def save_result():
    data = request.json

    # Get data from the JSON sent by the frontend
    patient_id = data.get('patient_id')
    filename = data.get('filename')
    analysis_class = data.get('analysis_class')
    confidence = data.get('confidence')
    doctor_id = session.get('user_id')  # Get doctor from session

    # Validation
    if not all([patient_id, filename, analysis_class, confidence, doctor_id]):
        return jsonify({'status': 'error', 'message': 'Missing data for saving.'}), 400

    db_connection = get_db_connection()
    if not db_connection:
        return jsonify({'status': 'error', 'message': 'Database connection failed.'}), 500

    try:
        cursor = db_connection.cursor()
        sql = """
            INSERT INTO analysis_results 
            (patient_id, doctor_id, image_filename, analysis_result, confidence_score) 
            VALUES (%s, %s, %s, %s, %s)
        """
        cursor.execute(sql, (patient_id, doctor_id, filename, analysis_class, float(confidence)))
        db_connection.commit()

        return jsonify({'status': 'success', 'message': 'Analysis saved successfully.'})

    except Error as e:
        print(f"DB Insert Error: {e}")
        return jsonify({'status': 'error', 'message': f'Failed to save result: {e}'}), 500
    finally:
        cursor.close()
        db_connection.close()


@app.route('/analysis-results')
@login_required(role='doctor')
def view_analysis_results():
    results = []
    db_connection = get_db_connection()
    if not db_connection:
        return render_template('analysis_results.html', results=results)

    try:
        cursor = db_connection.cursor(dictionary=True)
        # SQL query to join tables and get names
        sql = """
            SELECT 
                r.result_id, 
                p.name AS patient_name, 
                r.image_filename, 
                r.analysis_result, 
                r.confidence_score, 
                r.analysis_timestamp
            FROM 
                analysis_results r
            JOIN 
                patients p ON r.patient_id = p.patient_id
            WHERE 
                r.doctor_id = %s
            ORDER BY 
                r.analysis_timestamp DESC
        """
        cursor.execute(sql, (session['user_id'],))
        results = cursor.fetchall()

    except Error as e:
        flash(f'Could not load analysis results: {e}', 'danger')
    finally:
        cursor.close()
        db_connection.close()

    return render_template('analysis_results.html', results=results)


# --- Patient-Specific Routes ---
@app.route('/my_results')
@login_required(role='patient')
def patient_dashboard():
    results = []
    db_connection = get_db_connection()
    if not db_connection:
        return render_template('patient_dashboard.html', results=results)

    try:
        cursor = db_connection.cursor(dictionary=True)
        # SQL query to get results for the logged-in patient
        sql = """
            SELECT 
                r.result_id, 
                d.name AS doctor_name, 
                r.image_filename, 
                r.analysis_result, 
                r.confidence_score, 
                r.analysis_timestamp
            FROM 
                analysis_results r
            JOIN 
                doctors d ON r.doctor_id = d.doctor_id
            WHERE 
                r.patient_id = %s
            ORDER BY 
                r.analysis_timestamp DESC
        """
        cursor.execute(sql, (session['user_id'],))
        results = cursor.fetchall()

    except Error as e:
        flash(f'Could not load your results: {e}', 'danger')
    finally:
        cursor.close()
        db_connection.close()

    return render_template('patient_dashboard.html', results=results)


# --- Main execution ---
if __name__ == '__main__':
    app.run(debug=True)

