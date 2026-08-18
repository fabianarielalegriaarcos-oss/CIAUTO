"""
Vistas profesionales para la gestión de vehículos
Patrones: Repository, Service Layer, DTO pattern
"""
import csv
import io
import re
import logging
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass
from functools import wraps

import openpyxl
from django.contrib import messages
from django.core.paginator import Paginator
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.core.exceptions import ValidationError

from .models import (
    Agencia, Marca, Impresora, Vehiculo, ContadorEtiqueta,
    ExportacionExcel, SecuenciaExportacion
)
from .forms import (
    AgenciaForm, MarcaForm, ImpresoraForm, VehiculoForm,
    ImportarVehiculosForm
)

# Intentar importar InfoDiariaTaller si existe
try:
    from .models import InfoDiariaTaller
except ImportError:
    InfoDiariaTaller = None
    logger = logging.getLogger(__name__)
    logger.warning("InfoDiariaTaller no está disponible en models.py")

# =====================================================
# CONFIGURACIÓN
# =====================================================
logger = logging.getLogger(__name__)

# Constantes
PAGINATOR_SIZE = 20
MAX_ERRORS_DISPLAY = 5
MARCAS_FILTER_DIARIO = ['AMBACAR', 'AUTOMEKANO']


# =====================================================
# DECORADORES
# =====================================================
def handle_errors(view_func):
    """Decorador para manejo centralizado de errores"""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        try:
            return view_func(request, *args, **kwargs)
        except Exception as e:
            logger.error(f"Error en {view_func.__name__}: {str(e)}", exc_info=True)
            messages.error(request, f"Error: {str(e)}")
            return redirect('vehiculos:home')
    return wrapper


# =====================================================
# SERVICE LAYER
# =====================================================

class AgenciaService:
    """Servicio para gestión de agencias"""
    
    @staticmethod
    def get_default_agencia() -> Agencia:
        """Obtiene o crea la agencia por defecto"""
        agencia, created = Agencia.objects.get_or_create(
            nombre="Importación Manual",
            codigo="MAN"
        )
        if created:
            logger.info("Agencia por defecto creada")
        return agencia


class MarcaService:
    """Servicio para gestión de marcas"""
    
    @staticmethod
    def get_default_marca() -> Marca:
        """Obtiene o crea la marca por defecto"""
        agencia = AgenciaService.get_default_agencia()
        marca, created = Marca.objects.get_or_create(
            nombre="GENERICA",
            codigo="GEN",
            agencia=agencia
        )
        return marca
    
    @staticmethod
    def generar_codigo(nombre: str) -> str:
        """Genera código automático a partir del nombre"""
        # Limpiar y normalizar
        nombre_clean = re.sub(r'[^A-Za-z0-9]', '', nombre.upper())
        codigo = nombre_clean[:6]
        if len(codigo) < 3:
            codigo = nombre.upper()[:6]
        return codigo


class ImpresoraService:
    """Servicio para gestión de impresoras"""
    
    @staticmethod
    def get_default_impresora() -> Impresora:
        """Obtiene o crea la impresora por defecto"""
        agencia = AgenciaService.get_default_agencia()
        impresora, created = Impresora.objects.get_or_create(
            nombre_archivo="CREACION_MANUAL",
            agencia=agencia,
            defaults={'estado': 'ACTIVO'}
        )
        return impresora


class EtiquetaService:
    """Servicio para generación de etiquetas únicas"""
    
    @staticmethod
    @transaction.atomic
    def generar_etiqueta(marca: Marca) -> str:
        """Genera etiqueta única con formato: AGENCIA-MARCA-######"""
        agencia = marca.agencia
        
        # Usar select_for_update para evitar race conditions
        contador, _ = ContadorEtiqueta.objects.select_for_update().get_or_create(
            agencia=agencia, 
            marca=marca,
            defaults={'ultimo_numero': 0}
        )
        
        contador.ultimo_numero += 1
        contador.save()
        
        numero_formateado = str(contador.ultimo_numero).zfill(6)
        etiqueta = f"{agencia.codigo}-{marca.codigo}-{numero_formateado}"
        
        logger.debug(f"Etiqueta generada: {etiqueta}")
        return etiqueta


class CSVImportService:
    """Servicio para importación de vehículos desde CSV"""
    
    # Columnas requeridas
    REQUIRED_COLUMNS = {'VIN', 'MODELO', 'MOTOR', 'COLOR', 'AÑO'}
    
    @classmethod
    def detectar_delimitador(cls, primera_linea: str) -> str:
        """Detecta automáticamente el delimitador del CSV"""
        return '\t' if '\t' in primera_linea else ','
    
    @classmethod
    def leer_archivo(cls, archivo) -> Tuple[List[str], str]:
        """Lee el archivo con manejo de codificación"""
        raw_data = archivo.read()
        
        # Intentar diferentes codificaciones
        for encoding in ['utf-8-sig', 'utf-8', 'latin-1']:
            try:
                contenido = raw_data.decode(encoding).splitlines()
                return contenido, encoding
            except UnicodeDecodeError:
                continue
        
        raise ValueError("No se pudo determinar la codificación del archivo")
    
    @classmethod
    def normalizar_cabeceras(cls, fieldnames: List[str]) -> List[str]:
        """Normaliza nombres de columnas"""
        return [col.strip().upper() for col in fieldnames]
    
    @classmethod
    def validar_fila(cls, fila: Dict, idx: int) -> Tuple[bool, Optional[str], Optional[Dict]]:
        """Valida una fila del CSV y retorna datos limpios"""
        vin = fila.get('VIN', '').strip().upper()
        modelo = fila.get('MODELO', '').strip()
        motor = fila.get('MOTOR', '').strip()
        color = fila.get('COLOR', '').strip()
        anio_str = fila.get('AÑO', '').strip()
        
        # Validar campos requeridos
        if not all([vin, modelo, motor, color, anio_str]):
            return False, f'Fila {idx}: incompleta → {fila}', None
        
        # Validar año
        if not anio_str.isdigit():
            return False, f'Fila {idx}: año inválido "{anio_str}" para VIN {vin}', None
        
        # Validar duplicado
        if Vehiculo.objects.filter(vin=vin).exists():
            return False, f'Fila {idx}: VIN {vin} ya existe', None
        
        return True, None, {
            'vin': vin,
            'modelo': modelo,
            'motor': motor,
            'color': color,
            'anio': int(anio_str)
        }
    
    @classmethod
    def procesar_importacion(cls, archivo, agencia: Agencia, marca: Marca) -> Tuple[int, List[str]]:
        """Procesa la importación completa"""
        # Crear registro de impresora
        impresora = Impresora.objects.create(
            nombre_archivo=archivo.name,
            agencia=agencia,
            estado='IMPORTADO'
        )
        
        # Leer archivo
        try:
            lineas, encoding = cls.leer_archivo(archivo)
        except ValueError as e:
            impresora.delete()
            raise ValueError(str(e))
        
        if not lineas:
            impresora.delete()
            raise ValueError("El archivo está vacío")
        
        # Detectar delimitador
        delimitador = cls.detectar_delimitador(lineas[0])
        
        # Crear lector CSV
        reader = csv.DictReader(lineas, delimiter=delimitador)
        
        # Normalizar cabeceras
        if reader.fieldnames:
            columnas_normalizadas = cls.normalizar_cabeceras(reader.fieldnames)
            reader = csv.DictReader(lineas, delimiter=delimitador, fieldnames=columnas_normalizadas)
            next(reader, None)  # Saltar cabecera original
        
        # Validar columnas requeridas
        if not cls.REQUIRED_COLUMNS.issubset(set(reader.fieldnames or [])):
            impresora.delete()
            raise ValueError(
                f"Columnas requeridas: {', '.join(cls.REQUIRED_COLUMNS)}. "
                f"Detectadas: {reader.fieldnames}"
            )
        
        contador = 0
        errores = []
        
        for idx, fila in enumerate(reader, start=2):
            is_valid, error, datos = cls.validar_fila(fila, idx)
            
            if not is_valid:
                errores.append(error)
                continue
            
            # Crear vehículo
            try:
                etiqueta = EtiquetaService.generar_etiqueta(marca)
                Vehiculo.objects.create(
                    impresora=impresora,
                    marca=marca,
                    etiqueta=etiqueta,
                    anio=datos['anio'],
                    vin=datos['vin'],
                    motor=datos['motor'],
                    color=datos['color'],
                    modelo=datos['modelo'],
                    chasis=None,
                    lote=None
                )
                contador += 1
            except Exception as e:
                errores.append(f'Fila {idx}: error guardando {datos["vin"]}: {str(e)}')
        
        return contador, errores


class ExportacionService:
    """Servicio para exportación de datos"""
    
    @staticmethod
    @transaction.atomic
    def generar_numero_exportacion() -> int:
        """Genera número secuencial para exportación"""
        secuencia, _ = SecuenciaExportacion.objects.select_for_update().get_or_create(pk=1)
        secuencia.ultimo_numero += 1
        secuencia.save()
        return secuencia.ultimo_numero
    
    @classmethod
    def exportar_vehiculos(cls) -> Tuple[HttpResponse, int, bytes]:
        """Exporta vehículos a Excel y retorna response"""
        numero_export = cls.generar_numero_exportacion()
        
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Vehículos"
        
        # Estilos profesionales
        from openpyxl.styles import Font, Alignment, PatternFill
        
        headers = [
            'Etiqueta', 'Agencia', 'Marca', 'Año', 'Chasis', 
            'VIN', 'Motor', 'Color', 'Modelo', 'Lote', 'Fecha Registro'
        ]
        ws.append(headers)
        
        # Aplicar estilos al encabezado
        header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)
        
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        
        # Obtener datos
        vehiculos = Vehiculo.objects.select_related('marca__agencia').all().order_by('-fecha_registro')
        
        # Agregar datos
        for v in vehiculos:
            ws.append([
                v.etiqueta or '',
                v.marca.agencia.nombre if v.marca and v.marca.agencia else '',
                v.marca.nombre if v.marca else '',
                v.anio or '',
                v.chasis or '',
                v.vin or '',
                v.motor or '',
                v.color or '',
                v.modelo or '',
                v.lote or '',
                v.fecha_registro.strftime('%Y-%m-%d %H:%M:%S') if v.fecha_registro else ''
            ])
        
        # Autoajustar columnas
        for column in ws.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            ws.column_dimensions[column_letter].width = adjusted_width
        
        # Guardar en buffer
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        
        # Crear respuesta
        archivo_nombre = f"export_vehiculos_{numero_export:06d}.xlsx"
        
        # Guardar registro
        ExportacionExcel.objects.create(
            archivo=ContentFile(buffer.getvalue(), name=archivo_nombre),
            total_registros=vehiculos.count()
        )
        
        # Crear respuesta HTTP
        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{archivo_nombre}"'
        
        return response, vehiculos.count(), buffer.getvalue()


# =====================================================
# FUNCIONES AUXILIARES (PARA COMPATIBILIDAD)
# =====================================================

def obtener_agencia_defecto():
    """Función legacy para compatibilidad"""
    return AgenciaService.get_default_agencia()

def obtener_impresora_defecto():
    """Función legacy para compatibilidad"""
    return ImpresoraService.get_default_impresora()

def obtener_marca_defecto():
    """Función legacy para compatibilidad"""
    return MarcaService.get_default_marca()


# =====================================================
# VISTAS PRINCIPALES (PÚBLICAS)
# =====================================================

@handle_errors
def home(request):
    """Dashboard principal"""
    context = {
        'total_vehiculos': Vehiculo.objects.count(),
        'total_agencias': Agencia.objects.count(),
        'total_marcas': Marca.objects.count(),
    }
    return render(request, 'vehiculos/home.html', context)


# =====================================================
# VISTAS DE AGENCIA
# =====================================================

@handle_errors
def lista_agencias(request):
    """Lista todas las agencias"""
    agencias = Agencia.objects.all().order_by('nombre')
    
    context = {
        'agencias': agencias,
        'total_agencias': agencias.count(),
        'titulo': 'Lista de Agencias'
    }
    return render(request, 'vehiculos/agencia_list.html', context)


@handle_errors
def crear_agencia(request):
    """Crea una nueva agencia"""
    if request.method == 'POST':
        form = AgenciaForm(request.POST)
        if form.is_valid():
            agencia = form.save()
            messages.success(request, f'Agencia "{agencia.nombre}" creada correctamente.')
            logger.info(f"Agencia creada: {agencia.nombre}")
            return redirect('vehiculos:lista_agencias')
    else:
        form = AgenciaForm()
    
    return render(request, 'vehiculos/agencia_form.html', {
        'form': form,
        'titulo': 'Crear Agencia'
    })


@handle_errors
def editar_agencia(request, pk):
    """Edita una agencia existente"""
    agencia = get_object_or_404(Agencia, pk=pk)
    
    if request.method == 'POST':
        form = AgenciaForm(request.POST, instance=agencia)
        if form.is_valid():
            form.save()
            messages.success(request, f'Agencia "{agencia.nombre}" actualizada.')
            return redirect('vehiculos:lista_agencias')
    else:
        form = AgenciaForm(instance=agencia)
    
    return render(request, 'vehiculos/agencia_form.html', {
        'form': form,
        'agencia': agencia,
        'titulo': 'Editar Agencia'
    })


@handle_errors
def eliminar_agencia(request, pk):
    """Elimina una agencia"""
    agencia = get_object_or_404(Agencia, pk=pk)
    
    if request.method == 'POST':
        nombre = agencia.nombre
        agencia.delete()
        messages.success(request, f'Agencia "{nombre}" eliminada.')
        logger.info(f"Agencia eliminada: {nombre}")
        return redirect('vehiculos:lista_agencias')
    
    return render(request, 'vehiculos/agencia_confirm_delete.html', {
        'agencia': agencia
    })


# =====================================================
# VISTAS DE MARCA
# =====================================================

@handle_errors
def lista_marcas(request):
    """Lista todas las marcas"""
    marcas = Marca.objects.select_related('agencia').all().order_by('agencia', 'nombre')
    
    context = {
        'marcas': marcas,
        'total_marcas': marcas.count(),
        'titulo': 'Lista de Marcas'
    }
    return render(request, 'vehiculos/marca_list.html', context)


@handle_errors
def crear_marca(request):
    """Crea una nueva marca"""
    if request.method == 'POST':
        form = MarcaForm(request.POST)
        if form.is_valid():
            marca = form.save()
            messages.success(request, f'Marca "{marca.nombre}" creada correctamente.')
            return redirect('vehiculos:lista_marcas')
    else:
        form = MarcaForm()
    
    return render(request, 'vehiculos/marca_form.html', {
        'form': form,
        'titulo': 'Crear Marca'
    })


@handle_errors
def editar_marca(request, pk):
    """Edita una marca existente"""
    marca = get_object_or_404(Marca, pk=pk)
    
    if request.method == 'POST':
        form = MarcaForm(request.POST, instance=marca)
        if form.is_valid():
            form.save()
            messages.success(request, f'Marca "{marca.nombre}" actualizada.')
            return redirect('vehiculos:lista_marcas')
    else:
        form = MarcaForm(instance=marca)
    
    return render(request, 'vehiculos/marca_form.html', {
        'form': form,
        'marca': marca,
        'titulo': 'Editar Marca'
    })


@handle_errors
def eliminar_marca(request, pk):
    """Elimina una marca"""
    marca = get_object_or_404(Marca, pk=pk)
    
    if request.method == 'POST':
        nombre = marca.nombre
        marca.delete()
        messages.success(request, f'Marca "{nombre}" eliminada.')
        return redirect('vehiculos:lista_marcas')
    
    return render(request, 'vehiculos/marca_confirm_delete.html', {
        'marca': marca
    })


# =====================================================
# VISTAS DE VEHÍCULO
# =====================================================

@handle_errors
def lista_vehiculos(request):
    """Lista todos los vehículos con paginación y filtros"""
    # Construir queryset
    vehiculos_qs = Vehiculo.objects.select_related('marca__agencia').all().order_by('-fecha_registro')
    
    # Aplicar filtros si existen
    marca_filter = request.GET.get('marca')
    if marca_filter and marca_filter != 'todos':
        vehiculos_qs = vehiculos_qs.filter(marca_id=marca_filter)
    
    # Paginación
    paginator = Paginator(vehiculos_qs, PAGINATOR_SIZE)
    page = request.GET.get('page')
    vehiculos_page = paginator.get_page(page)
    
    context = {
        'vehiculos': vehiculos_page,
        'total_vehiculos': vehiculos_qs.count(),
        'total_marcas': Marca.objects.count(),
        'total_agencias': Agencia.objects.count(),
        'marcas_list': Marca.objects.all().order_by('nombre'),
        'marca_seleccionada': marca_filter,
    }
    return render(request, 'vehiculos/vehiculo_list.html', context)


@handle_errors
def detalle_vehiculo(request, pk):
    """Muestra el detalle de un vehículo específico"""
    vehiculo = get_object_or_404(
        Vehiculo.objects.select_related('marca__agencia'),
        pk=pk
    )
    return render(request, 'vehiculos/vehiculo_detail.html', {'vehiculo': vehiculo})


@handle_errors
def crear_vehiculo(request):
    """Crea un nuevo vehículo"""
    impresora_def = ImpresoraService.get_default_impresora()
    
    if request.method == 'POST':
        form = VehiculoForm(request.POST)
        if form.is_valid():
            vehiculo = form.save(commit=False)
            vehiculo.impresora = impresora_def
            
            # Generar etiqueta
            marca_seleccionada = form.cleaned_data['marca']
            vehiculo.etiqueta = EtiquetaService.generar_etiqueta(marca_seleccionada)
            
            vehiculo.save()
            messages.success(request, f'✅ Vehículo creado con etiqueta {vehiculo.etiqueta}.')
            logger.info(f"Vehículo creado: {vehiculo.etiqueta}")
            return redirect('vehiculos:lista_vehiculos')
    else:
        form = VehiculoForm()
    
    marcas = Marca.objects.select_related('agencia').all().order_by('nombre')
    
    return render(request, 'vehiculos/vehiculo_form.html', {
        'form': form,
        'marcas': marcas,
        'titulo': 'Crear Vehículo'
    })


@handle_errors
def editar_vehiculo(request, pk):
    """Edita un vehículo existente"""
    vehiculo = get_object_or_404(Vehiculo, pk=pk)
    
    if request.method == 'POST':
        form = VehiculoForm(request.POST, instance=vehiculo)
        if form.is_valid():
            vehiculo = form.save(commit=False)
            
            # Regenerar etiqueta si cambió la marca
            marca_nueva = form.cleaned_data['marca']
            if vehiculo.marca.id != marca_nueva.id:
                vehiculo.etiqueta = EtiquetaService.generar_etiqueta(marca_nueva)
                messages.info(request, 'La etiqueta fue regenerada debido al cambio de marca.')
            
            vehiculo.save()
            messages.success(request, '✅ Vehículo actualizado correctamente.')
            return redirect('vehiculos:lista_vehiculos')
    else:
        form = VehiculoForm(instance=vehiculo)
    
    marcas = Marca.objects.select_related('agencia').all().order_by('nombre')
    
    return render(request, 'vehiculos/vehiculo_form.html', {
        'form': form,
        'vehiculo': vehiculo,
        'marcas': marcas,
        'titulo': 'Editar Vehículo'
    })


@handle_errors
def eliminar_vehiculo(request, pk):
    """Elimina un vehículo"""
    vehiculo = get_object_or_404(Vehiculo, pk=pk)
    
    if request.method == 'POST':
        etiqueta = vehiculo.etiqueta
        vehiculo.delete()
        messages.success(request, f'✅ Vehículo {etiqueta} eliminado.')
        return redirect('vehiculos:lista_vehiculos')
    
    return render(request, 'vehiculos/vehiculo_confirm_delete.html', {
        'vehiculo': vehiculo
    })


# =====================================================
# VISTAS DE IMPRESORA
# =====================================================

@handle_errors
def lista_impresoras(request):
    """Lista todas las impresoras"""
    impresoras = Impresora.objects.select_related('agencia').all().order_by('-fecha_importacion')
    
    return render(request, 'vehiculos/impresora_list.html', {
        'impresoras': impresoras
    })


@handle_errors
def crear_impresora(request):
    """Crea un registro de impresora"""
    if request.method == 'POST':
        form = ImpresoraForm(request.POST)
        if form.is_valid():
            impresora = form.save()
            messages.success(request, f'Impresora "{impresora.nombre_archivo}" creada.')
            return redirect('vehiculos:lista_impresoras')
    else:
        form = ImpresoraForm()
    
    return render(request, 'vehiculos/impresora_form.html', {
        'form': form,
        'titulo': 'Crear Impresora'
    })


# =====================================================
# VISTAS DE IMPORTACIÓN/EXPORTACIÓN
# =====================================================

@handle_errors
def importar_vehiculos(request):
    """Importa vehículos desde archivo CSV"""
    if request.method == 'POST':
        form = ImportarVehiculosForm(request.POST, request.FILES)
        if form.is_valid():
            agencia = form.cleaned_data['agencia']
            marca = form.cleaned_data['marca']
            archivo = request.FILES['archivo']
            
            try:
                contador, errores = CSVImportService.procesar_importacion(archivo, agencia, marca)
                
                if contador > 0:
                    messages.success(request, f'✅ {contador} vehículos importados correctamente.')
                else:
                    messages.warning(request, '⚠️ No se importó ningún vehículo.')
                
                if errores:
                    for error in errores[:MAX_ERRORS_DISPLAY]:
                        messages.warning(request, error)
                    if len(errores) > MAX_ERRORS_DISPLAY:
                        messages.warning(request, f'... y {len(errores) - MAX_ERRORS_DISPLAY} errores más.')
                
            except ValueError as e:
                messages.error(request, f'Error en la importación: {str(e)}')
            except Exception as e:
                logger.error(f"Error inesperado en importación: {str(e)}", exc_info=True)
                messages.error(request, f'Error inesperado: {str(e)}')
            
            return redirect('vehiculos:lista_vehiculos')
    else:
        form = ImportarVehiculosForm()
    
    return render(request, 'vehiculos/importar.html', {
        'form': form,
        'titulo': 'Importar Vehículos'
    })


@handle_errors
def exportar_vehiculos_excel(request):
    """Exporta todos los vehículos a Excel"""
    try:
        response, count, _ = ExportacionService.exportar_vehiculos()
        return response
    except Exception as e:
        logger.error(f"Error en exportación: {str(e)}", exc_info=True)
        messages.error(request, f'Error al exportar: {str(e)}')
        return redirect('vehiculos:lista_vehiculos')


# =====================================================
# VISTAS AJAX
# =====================================================

@require_http_methods(["POST"])
def crear_marca_ajax(request):
    """Vista AJAX para crear marca desde modal"""
    if not request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': False, 'error': 'Método no permitido'}, status=400)
    
    nombre = request.POST.get('nombre', '').strip().upper()
    
    if not nombre:
        return JsonResponse({'success': False, 'error': 'El nombre de la marca es requerido'})
    
    if Marca.objects.filter(nombre=nombre).exists():
        return JsonResponse({'success': False, 'error': 'Esta marca ya existe'})
    
    agencia_def = AgenciaService.get_default_agencia()
    codigo = MarcaService.generar_codigo(nombre)
    
    try:
        marca = Marca.objects.create(
            nombre=nombre,
            codigo=codigo,
            agencia=agencia_def
        )
        logger.info(f"Marca creada vía AJAX: {marca.nombre}")
        return JsonResponse({
            'success': True,
            'marca_id': marca.id,
            'marca_nombre': marca.nombre,
            'marca_codigo': marca.codigo
        })
    except Exception as e:
        logger.error(f"Error creando marca vía AJAX: {str(e)}")
        return JsonResponse({'success': False, 'error': str(e)})


# =====================================================
# DASHBOARD E INFORMACIÓN DIARIA (OPCIONAL)
# =====================================================

@handle_errors
def dashboard_info_diaria(request):
    """Dashboard para información diaria de talleres"""
    if InfoDiariaTaller is None:
        messages.warning(request, 'Módulo de información diaria no disponible. Ejecute migraciones.')
        return redirect('vehiculos:home')
    
    marcas = Marca.objects.select_related('agencia').filter(
        nombre__in=MARCAS_FILTER_DIARIO
    ).order_by('nombre')
    
    fecha_actual = timezone.now().date()
    fecha_seleccionada = request.GET.get('fecha', fecha_actual)
    
    # Obtener datos existentes para la fecha
    info_existente = InfoDiariaTaller.objects.filter(
        fecha=fecha_seleccionada,
        marca__in=marcas
    ).select_related('marca')
    
    info_dict = {info.marca_id: info for info in info_existente}
    
    context = {
        'marcas': marcas,
        'fecha_seleccionada': fecha_seleccionada,
        'fecha_actual': fecha_actual,
        'info_dict': info_dict,
    }
    return render(request, 'vehiculos/info_diaria_dashboard.html', context)


@handle_errors
def info_diaria_ajax(request):
    """API para obtener información diaria (JSON)"""
    if InfoDiariaTaller is None:
        return JsonResponse({'error': 'Módulo no disponible'}, status=503)
    
    if request.method != 'GET':
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    
    if not request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'error': 'Solicitud AJAX requerida'}, status=400)
    
    marca_nombre = request.GET.get('marca')
    fecha_str = request.GET.get('fecha')
    
    if not marca_nombre:
        return JsonResponse({'error': 'Marca no especificada'}, status=400)
    
    try:
        marca = Marca.objects.get(nombre=marca_nombre)
        fecha = fecha_str if fecha_str else timezone.now().date()
        
        # Buscar información existente
        info, created = InfoDiariaTaller.objects.get_or_create(
            marca=marca,
            fecha=fecha,
            defaults={
                'ingresos': 0,
                'servicios_realizados': 0,
                'estado': 'ACTIVO',
                'observaciones': ''
            }
        )
        
        return JsonResponse({
            'id': info.id,
            'marca': info.marca.nombre,
            'fecha': info.fecha.isoformat(),
            'ingresos': float(info.ingresos),
            'servicios_realizados': info.servicios_realizados,
            'estado': info.estado,
            'observaciones': info.observaciones or '',
        })
    except Marca.DoesNotExist:
        return JsonResponse({'error': 'Marca no encontrada'}, status=404)
    except Exception as e:
        logger.error(f"Error en info_diaria_ajax: {str(e)}")
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
@handle_errors
def guardar_info_diaria(request):
    """Guarda información diaria (POST)"""
    import json
    
    if InfoDiariaTaller is None:
        return JsonResponse({'error': 'Módulo no disponible'}, status=503)
    
    if request.method != 'POST':
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    
    try:
        data = json.loads(request.body)
        
        marca_id = data.get('marca_id')
        fecha = data.get('fecha')
        ingresos = data.get('ingresos', 0)
        servicios = data.get('servicios_realizados', 0)
        estado = data.get('estado', 'ACTIVO')
        observaciones = data.get('observaciones', '')
        
        if not marca_id or not fecha:
            return JsonResponse({'success': False, 'error': 'Datos incompletos'}, status=400)
        
        marca = get_object_or_404(Marca, pk=marca_id)
        
        info, created = InfoDiariaTaller.objects.update_or_create(
            marca=marca,
            fecha=fecha,
            defaults={
                'ingresos': ingresos,
                'servicios_realizados': servicios,
                'estado': estado,
                'observaciones': observaciones
            }
        )
        
        action = "creado" if created else "actualizado"
        logger.info(f"Info diaria {action} para {marca.nombre} en {fecha}")
        
        return JsonResponse({
            'success': True,
            'message': f'Información {action} correctamente',
            'id': info.id
        })
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'JSON inválido'}, status=400)
    except Exception as e:
        logger.error(f"Error guardando info diaria: {str(e)}", exc_info=True)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@handle_errors
def info_diaria_lista(request):
    """Lista histórica de información diaria"""
    if InfoDiariaTaller is None:
        messages.warning(request, 'Módulo de información diaria no disponible. Ejecute migraciones.')
        return redirect('vehiculos:home')
    
    from django.db.models import Q
    
    # Obtener filtros
    marca_id = request.GET.get('marca')
    fecha_inicio = request.GET.get('fecha_inicio')
    fecha_fin = request.GET.get('fecha_fin')
    
    queryset = InfoDiariaTaller.objects.select_related('marca').all().order_by('-fecha', 'marca__nombre')
    
    if marca_id and marca_id != 'todos':
        queryset = queryset.filter(marca_id=marca_id)
    
    if fecha_inicio:
        queryset = queryset.filter(fecha__gte=fecha_inicio)
    
    if fecha_fin:
        queryset = queryset.filter(fecha__lte=fecha_fin)
    
    paginator = Paginator(queryset, PAGINATOR_SIZE)
    page = request.GET.get('page')
    info_page = paginator.get_page(page)
    
    context = {
        'info_list': info_page,
        'marcas': Marca.objects.all().order_by('nombre'),
        'marca_seleccionada': marca_id,
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
    }
    return render(request, 'vehiculos/info_diaria_lista.html', context)


# =====================================================
# VISTAS DE QR (AGREGADAS)
# =====================================================

@handle_errors
def lista_qr_vehiculos(request):
    """Lista todos los vehículos con sus QR para impresión"""
    vehiculos = Vehiculo.objects.select_related('marca__agencia').all().order_by('etiqueta')
    
    context = {
        'vehiculos': vehiculos,
        'total_vehiculos': vehiculos.count(),
    }
    return render(request, 'vehiculos/qr_lista.html', context)


@handle_errors
def descargar_qr(request, pk):
    """Descarga el código QR de un vehículo como imagen PNG"""
    vehiculo = get_object_or_404(Vehiculo, pk=pk)
    
    try:
        from .utils.qr_generator import QRGenerator
    except ImportError:
        messages.error(request, 'Módulo de generación QR no disponible')
        return redirect('vehiculos:lista_vehiculos')
    
    try:
        import base64
        qr_base64 = QRGenerator.generar_qr(vehiculo)
        img_data = base64.b64decode(qr_base64.split(',')[1])
        
        response = HttpResponse(img_data, content_type='image/png')
        response['Content-Disposition'] = f'attachment; filename="qr_{vehiculo.etiqueta.replace("-", "_")}.png"'
        return response
    except Exception as e:
        logger.error(f"Error descargando QR: {str(e)}")
        messages.error(request, f'Error al descargar QR: {str(e)}')
        return redirect('vehiculos:detalle_vehiculo', pk=pk)


@handle_errors
def vehiculo_qr_json(request, pk):
    """Retorna el QR en formato JSON para AJAX"""
    vehiculo = get_object_or_404(Vehiculo, pk=pk)
    
    try:
        from .utils.qr_generator import QRGenerator
    except ImportError:
        return JsonResponse({'error': 'Módulo de generación QR no disponible'}, status=503)
    
    try:
        data = {
            'id': vehiculo.id,
            'etiqueta': vehiculo.etiqueta,
            'vin': vehiculo.vin,
            'marca': vehiculo.marca.nombre if vehiculo.marca else '',
            'modelo': vehiculo.modelo,
            'anio': vehiculo.anio,
            'color': vehiculo.color,
            'motor': vehiculo.motor,
            'qr_base64': QRGenerator.generar_qr(vehiculo),
        }
        return JsonResponse(data)
    except Exception as e:
        logger.error(f"Error generando QR JSON: {str(e)}")
        return JsonResponse({'error': str(e)}, status=500)


@handle_errors
def qr_etiqueta(request, etiqueta):
    """Vista para ver QR de un vehículo por su etiqueta"""
    vehiculo = get_object_or_404(Vehiculo, etiqueta=etiqueta)
    
    try:
        from .utils.qr_generator import QRGenerator
        qr_base64 = QRGenerator.generar_qr(vehiculo)
    except ImportError:
        messages.error(request, 'Módulo de generación QR no disponible')
        return redirect('vehiculos:lista_vehiculos')
    
    context = {
        'vehiculo': vehiculo,
        'qr_base64': qr_base64,
    }
    return render(request, 'vehiculos/qr_etiqueta.html', context)