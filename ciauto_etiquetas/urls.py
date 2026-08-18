from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    
    # 👇 NUEVO: rutas de login/logout
    path('accounts/', include('django.contrib.auth.urls')),
    
    # 👇 TU APP REAL
    path('', include('vehiculos.urls')),
]

# archivos media en desarrollo
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)