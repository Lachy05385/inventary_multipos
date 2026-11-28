from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from datetime import datetime
import uvicorn
import os
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
# Importar componentes de la base de datos
from database.database import engine, Base, get_db
from fastapi.exceptions import RequestValidationError
# Importar modelos para crear las tablas
from models.user_models import Base as UserBase
from models.inventory_models import Base as InventoryBase
from models.cash_models import Base as CashBase
from models.relationships1 import *

# Importar routers
from routers import auth, users, categories, warehouse, pos, cash, suppliers, pages

# Crear todas las tablas en la base de datos
Base.metadata.create_all(bind=engine)

# Inicializar FastAPI
app = FastAPI(
    title="Sistema de Inventarios Multi-POS",
    description="""
    Sistema completo de gestión de inventarios para negocios con múltiples puntos de venta.

    ## Características
    * 🔐 Autenticación JWT con roles de usuario
    * 🏭 Gestión de Almacén Central
    * 🏪 Puntos de Venta Múltiples
    * 📦 Control de Inventario en tiempo real
    * 💰 Gestión de Efectivo y cajas registradoras
    * 📊 Reportes y Dashboard
    """,
    version="1.0.0",
    contact={"name": "Soporte Técnico", "email": "soporte@inventarios.com"},
    license_info={"name": "MIT", "url": "https://opensource.org/licenses/MIT"}
)

# ========== CORS ==========
'''app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # En producción, especifica dominios exactos
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)'''

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    print("\n>>> 422 DETAILS >>>")
    for err in exc.errors():
        print("   loc:", err.get("loc"))
        print("   msg:", err.get("msg"))
        print("   type:", err.get("type"))
        print("   input:", repr(err.get("input")))
        print("   ---")
    return JSONResponse(status_code=422, content={"detail": exc.errors()})








class FormDebugMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method == "POST" and request.url.path.endswith("/products"):
            content_type = request.headers.get("content-type", "")
            print("\n========== DEBUG /products ==========")
            print("Content-Type:", content_type)
            print("Headers:", dict(request.headers))

            if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
                # ⚠️ Importante: leer el form aquí consume el body.
                # Starlette cachea el form, así que FastAPI podrá leerlo después.
                form = await request.form()
                for key, value in form.multi_items():
                    if hasattr(value, "filename"):  # es un UploadFile
                        print(f"  [FILE] {key}: filename={value.filename!r}, "
                              f"content_type={value.content_type!r}, size=?")
                    else:
                        print(f"  [FIELD] {key}: {value!r} (tipo={type(value).__name__})")
            else:
                body = await request.body()
                print("Body crudo:", body[:500])
            print("=====================================\n")

        response = await call_next(request)
        return response


app.add_middleware(FormDebugMiddleware)


# ========== ARCHIVOS ESTÁTICOS ==========
# Verificar que el directorio existe (solo para CSS, JS e imágenes)
if not os.path.exists("static"):
    os.makedirs("static", exist_ok=True)

app.mount("/static", StaticFiles(directory="static"), name="static")

# ========== ROUTERS API ==========
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(categories.router)
app.include_router(warehouse.router)
app.include_router(pos.router)
app.include_router(cash.router)
app.include_router(suppliers.router)

# ========== ROUTER PÁGINAS HTML (al final) ==========
app.include_router(pages.router)

# ========== HEALTH & INFO ==========
@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "database": "connected"
    }


@app.get("/system/info")
async def system_info(db: Session = Depends(get_db)):
    try:
        from models.user_models import User
        from models.inventory_models import Product, POSLocation
        from models.cash_models import Sale

        total_users = db.query(User).count()
        total_products = db.query(Product).count()
        total_pos_locations = db.query(POSLocation).count()
        total_sales = db.query(Sale).count()

        today = datetime.now().date()
        today_sales = db.query(Sale).filter(Sale.sale_date >= today).count()

        return {
            "system": "Inventory Management System",
            "version": "1.0.0",
            "status": "operational",
            "timestamp": datetime.now().isoformat(),
            "statistics": {
                "total_users": total_users,
                "total_products": total_products,
                "total_pos_locations": total_pos_locations,
                "total_sales": total_sales,
                "today_sales": today_sales
            }
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error retrieving system info: {str(e)}"
        )

# ========== MIDDLEWARE DE LOGGING ==========
@app.middleware("http")
async def log_requests(request, call_next):
    start_time = datetime.now()
    response = await call_next(request)
    process_time = (datetime.now() - start_time).total_seconds() * 1000
    print(f"{request.method} {request.url.path} - Status: {response.status_code} - Time: {process_time:.2f}ms")
    return response

# ========== MANEJO DE ERRORES ==========
@app.exception_handler(404)
async def not_found_exception_handler(request, exc):
    # Si la ruta empieza con /static, dejar que FastAPI maneje el 404 normalmente
    if request.url.path.startswith("/static"):
        return JSONResponse(
            status_code=404,
            content={"error": "Archivo no encontrado", "path": request.url.path}
        )
    return JSONResponse(
        status_code=404,
        content={
            "error": "Recurso no encontrado",
            "path": request.url.path,
            "message": "El endpoint solicitado no existe"
        }
    )


@app.exception_handler(500)
async def internal_server_error_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={
            "error": "Error interno del servidor",
            "path": request.url.path,
            "message": "Ocurrió un error inesperado"
        }
    )

# ========== CONFIGURACIÓN PARA DESARROLLO ==========
'''if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )'''