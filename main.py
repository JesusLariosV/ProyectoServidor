from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
import sqlite3, jwt, datetime, io, csv, qrcode, os

app = FastAPI(title="Control de Asistencia QR")
SECRET_KEY = "clave_secreta_proyecto_final"

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def init_db():
    conn = sqlite3.connect("asistencia.db")
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS usuarios (id INTEGER PRIMARY KEY, nombre TEXT, matricula TEXT UNIQUE)")
    c.execute("CREATE TABLE IF NOT EXISTS asistencias (id INTEGER PRIMARY KEY, usuario_id INTEGER, fecha TEXT, estado TEXT)")
    conn.commit()
    conn.close()

init_db()

# Ruta principal: muestra el escáner directamente con el HTTPS de Azure
@app.get("/", response_class=HTMLResponse)
def ver_escaner():
    with open("escaner.html", "r", encoding="utf-8") as f:
        return f.read()

@app.post("/usuarios/")
def crear_usuario(nombre: str, matricula: str):
    conn = sqlite3.connect("asistencia.db")
    try:
        conn.execute("INSERT INTO usuarios (nombre, matricula) VALUES (?, ?)", (nombre, matricula))
        conn.commit()
        return {"mensaje": f"Usuario {nombre} registrado"}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="La matrícula ya existe")
    finally:
        conn.close()

@app.get("/qr/{matricula}")
def generar_qr(matricula: str):
    conn = sqlite3.connect("asistencia.db")
    user = conn.execute("SELECT id, nombre FROM usuarios WHERE matricula = ?", (matricula,)).fetchone()
    conn.close()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    payload = {
        "user_id": user[0],
        "nombre": user[1],
        "exp": datetime.datetime.utcnow() + datetime.timedelta(minutes=5)
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm="HS256")

    img = qrcode.make(token)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")

@app.post("/escanear/")
def registrar_asistencia(token: str):
    try:
        datos = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=400, detail="El código QR ha expirado")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=400, detail="Código QR inválido")

    ahora = datetime.datetime.now()
    estado = "Retardo" if (ahora.hour > 8 or (ahora.hour == 8 and ahora.minute > 15)) else "A tiempo"
    fecha_str = ahora.strftime("%Y-%m-%d %H:%M:%S")

    conn = sqlite3.connect("asistencia.db")
    conn.execute("INSERT INTO asistencias (usuario_id, fecha, estado) VALUES (?, ?, ?)", (datos["user_id"], fecha_str, estado))
    conn.commit()
    conn.close()

    return {"acceso": "PERMITIDO", "alumno": datos["nombre"], "hora": fecha_str, "estado": estado}

@app.get("/reporte/")
def descargar_reporte():
    conn = sqlite3.connect("asistencia.db")
    filas = conn.execute("""
        SELECT u.matricula, u.nombre, a.fecha, a.estado 
        FROM asistencias a JOIN usuarios u ON a.usuario_id = u.id
    """).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Matricula", "Nombre", "Fecha y Hora", "Estado"])
    writer.writerows(filas)
    
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=asistencias.csv"}
    )