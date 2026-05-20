import os
import pickle
import hashlib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler
import tensorflow as tf
from tensorflow.keras.models import Sequential
from tensorflow.keras.layers import Dense, LSTM, Dropout, Reshape, BatchNormalization, GaussianNoise
from tensorflow.keras.regularizers import l2

# 1. SETUP PATHS
_BASE = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(_BASE, "..", "Final_Outputs")
CSV_PATH = os.path.join(_BASE, "training_data.csv")

if not os.path.exists(OUTPUT_DIR):
    os.makedirs(OUTPUT_DIR)

# Configuration Constants
HARD_SUBJECTS = {"DS", "COA", "AI", "ML", "TOC", "CD", "BDA", "DBMS", "CN", "OS", "AM", "CG", "SE", "MATHEMATICS", "PHYSICS"}
HASH_SPACE = 50

# Map string slots to numbers for the model
SLOT_MAP = {
    "9-10 AM": 1, "10-11 AM": 2, "11-12 PM": 3, 
    "1-2 PM": 4, "2-3 PM": 5, "3-4 PM": 6, "4-5 PM": 7
}

# Deterministic Feature Hashing using MD5
def hash_feature(value, space=HASH_SPACE):
    h = hashlib.md5(str(value).strip().upper().encode('utf-8')).hexdigest()
    return int(h, 16) % space

# 2. GENERATE SYNTHETIC DATA
np.random.seed(42)
days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']
subjects = list(HARD_SUBJECTS) + ['English', 'History', 'Biology', 'Management']
teachers = ['Dr. Patel', 'Mr. Mehta', 'Mr. Sharma', 'Dr. Singh', 'Ms. Verma']
rooms = ['Room 101', 'Room 102', 'Lab A', 'Lab B']
divisions = ['Div A', 'Div B', 'Div C']

raw_data = []
for _ in range(6000): 
    slot = np.random.randint(1, 8)
    day = np.random.choice(days)
    subj = np.random.choice(subjects)
    teach = np.random.choice(teachers)
    room = np.random.choice(rooms)
    div = np.random.choice(divisions)
    raw_data.append([div, subj, teach, room, day, slot])
    
df = pd.DataFrame(raw_data, columns=['division', 'subject', 'teacher', 'room', 'day', 'slot'])
print(f"[OK] Generated {len(df)} synthetic records for robust training.")

# 3. MERGE REAL DATA IF AVAILABLE
if os.path.exists(CSV_PATH):
    print("[OK] Loading REAL generated data from CSV...")
    df_real = pd.read_csv(CSV_PATH)
    df_real.columns = [c.lower() for c in df_real.columns]
    
    # Map string slots to numeric slots
    df_real['slot'] = df_real['slot'].apply(lambda x: SLOT_MAP.get(str(x).strip(), 1))
    
    # Extract only matching columns
    df_real = df_real[['division', 'subject', 'teacher', 'room', 'day', 'slot']]
    df = pd.concat([df, df_real], ignore_index=True)
    print(f"[OK] Total dataset size after merging real data: {len(df)}")

# 4. CALCULATE REALISTIC QUALITY SCORING
def calculate_realistic_score(row):
    score = 0.5
    subject = str(row['subject']).upper()
    slot_no = int(row['slot'])
    
    is_hard = any(h in subject for h in HARD_SUBJECTS)
    if is_hard:
        if slot_no in {1, 2, 3}: score += 0.35
        elif slot_no in {4, 5}: score += 0.10
        else: score -= 0.25
    
    if slot_no == 7: score -= 0.15
    
    # Injecting 15% Random Noise to prevent overfitting
    if np.random.rand() < 0.15:
        score += np.random.uniform(-0.2, 0.2)
        
    return np.clip(score, 0.0, 1.0)

df['score'] = df.apply(calculate_realistic_score, axis=1)
print("[OK] Score distribution loaded with realistic variance.")

# 5. FEATURE HASHING & SCALING
categorical_cols = ["subject", "teacher", "room", "division", "day"]
for col in categorical_cols:
    df[col + "_hash"] = df[col].apply(lambda x: hash_feature(x))

feature_cols = ["slot", "subject_hash", "teacher_hash", "room_hash", "division_hash", "day_hash"]

X = df[feature_cols].values
y = df["score"].values

# Scale features
scaler = MinMaxScaler()
X_scaled = scaler.fit_transform(X)

# Save the scaler
with open(os.path.join(OUTPUT_DIR, "lstm_scaler.pkl"), "wb") as f:
    pickle.dump(scaler, f)
print("[OK] Scaler saved successfully.")

X_train, X_test, y_train, y_test = train_test_split(X_scaled, y, test_size=0.2, random_state=42)

# 6. BUILD LSTM MODEL
model = Sequential()

# Input Reshape for LSTM Sequence
model.add(Reshape((1, len(feature_cols)), input_shape=(len(feature_cols),)))

# Add Gaussian Noise to inputs during training phase (Prevents Overfitting)
model.add(GaussianNoise(0.05))

# LSTM Layer with L2 Regularization
model.add(LSTM(32, activation='relu', kernel_regularizer=l2(0.001), return_sequences=False))
model.add(BatchNormalization())
model.add(Dropout(0.3))

# Dense Layers with regularizers
model.add(Dense(64, activation='relu', kernel_regularizer=l2(0.001)))
model.add(Dropout(0.3))
model.add(Dense(32, activation='relu'))

# Output clamped between 0 and 1
model.add(Dense(1, activation='sigmoid'))

optimizer = tf.keras.optimizers.Adam(learning_rate=0.0005)
model.compile(optimizer=optimizer, loss='mse', metrics=['mae'])

model.summary()

# 7. TRAIN BALANCED LSTM MODEL
print("[INFO] Training Balanced LSTM Model...")
history = model.fit(
    X_train, y_train, 
    epochs=40, 
    batch_size=64, 
    validation_split=0.2, 
    verbose=1
)
print("[OK] Balanced Model Training Finished.")

# 8. SAVE THE TRAINED MODEL
model.save(os.path.join(OUTPUT_DIR, "lstm_model.keras"))
print("[OK] Keras LSTM Model Saved Successfully.")
print("[INFO] Export for web server: python backend/convert_to_onnx.py")