from django.urls import path
from . import views

app_name = 'vehiculos'

urlpatterns = [
    # Home
    path('', views.home, name='home'),

    # Agencias
    path('agencias/', views.lista_agencias, name='lista_agencias'),
    path('agencias/crear/', views.crear_agencia, name='crear_agencia'),
    path('agencias/editar/<int:pk>/', views.editar_agencia, name='editar_agencia'),
    path('agencias/eliminar/<int:pk>/', views.eliminar_agencia, name='eliminar_agencia'),

    # Marcas
    path('marcas/', views.lista_marcas, name='lista_marcas'),
    path('marcas/crear/', views.crear_marca, name='crear_marca'),
    path('marcas/crear-ajax/', views.crear_marca_ajax, name='crear_marca_ajax'),
    path('marcas/editar/<int:pk>/', views.editar_marca, name='editar_marca'),
    path('marcas/eliminar/<int:pk>/', views.eliminar_marca, name='eliminar_marca'),

    # ============================================================
    # ✅ VEHÍCULOS - CORREGIDO: usa 'lista_vehiculos' (coincide con views.py)
    # ============================================================
    path('vehiculos/', views.lista_vehiculos, name='lista_vehiculos'),
    path('vehiculos/<int:pk>/', views.detalle_vehiculo, name='detalle_vehiculo'),
    path('vehiculos/crear/', views.crear_vehiculo, name='crear_vehiculo'),
    path('vehiculos/editar/<int:pk>/', views.editar_vehiculo, name='editar_vehiculo'),
    path('vehiculos/eliminar/<int:pk>/', views.eliminar_vehiculo, name='eliminar_vehiculo'),
    # ============================================================

    # Impresoras
    path('impresoras/', views.lista_impresoras, name='lista_impresoras'),
    path('impresoras/crear/', views.crear_impresora, name='crear_impresora'),

    # Importación masiva
    path('importar/', views.importar_vehiculos, name='importar_vehiculos'),

    # Exportación
    path('exportar-excel/', views.exportar_vehiculos_excel, name='exportar_excel'),

    # Información diaria
    path('info-diaria/', views.dashboard_info_diaria, name='info_diaria_dashboard'),
    path('info-diaria/ajax/', views.info_diaria_ajax, name='info_diaria_ajax'),
    path('info-diaria/guardar/', views.guardar_info_diaria, name='guardar_info_diaria'),
    path('info-diaria/lista/', views.info_diaria_lista, name='info_diaria_lista'),

    # QR - Códigos QR para vehículos
    path('vehiculos/qr-lista/', views.lista_qr_vehiculos, name='qr_lista'),
    path('vehiculos/qr-descargar/<int:pk>/', views.descargar_qr, name='descargar_qr'),
    path('vehiculos/<int:pk>/qr-json/', views.vehiculo_qr_json, name='vehiculo_qr_json'),
    path('vehiculos/qr/etiqueta/<str:etiqueta>/', views.qr_etiqueta, name='qr_etiqueta'),
]