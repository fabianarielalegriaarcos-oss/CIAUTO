from django.contrib import admin
from .models import Agencia, Marca, Impresora, Vehiculo, ContadorEtiqueta, ExportacionExcel, SecuenciaExportacion

@admin.register(Agencia)
class AgenciaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'codigo')
    search_fields = ('nombre', 'codigo')
    ordering = ('nombre',)


@admin.register(Marca)
class MarcaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'codigo', 'agencia')
    list_filter = ('agencia',)
    search_fields = ('nombre', 'codigo')
    ordering = ('agencia', 'nombre')
    
    # Autocompletar para mejor UX
    autocomplete_fields = ('agencia',)


@admin.register(Impresora)
class ImpresoraAdmin(admin.ModelAdmin):
    list_display = ('nombre_archivo', 'agencia', 'fecha_importacion', 'estado')
    list_filter = ('agencia', 'estado')
    search_fields = ('nombre_archivo',)
    ordering = ('-fecha_importacion',)
    
    readonly_fields = ('fecha_importacion',)
    
    fieldsets = (
        (None, {
            'fields': ('nombre_archivo', 'agencia', 'estado')
        }),
        ('Información de importación', {
            'fields': ('fecha_importacion',),
            'classes': ('collapse',)
        }),
    )


@admin.register(Vehiculo)
class VehiculoAdmin(admin.ModelAdmin):
    # Listado de columnas
    list_display = ('etiqueta', 'marca', 'modelo', 'anio', 'chasis', 'color', 'fecha_registro')
    
    # Filtros laterales
    list_filter = ('marca__agencia', 'marca', 'anio')
    
    # Búsqueda
    search_fields = ('etiqueta', 'chasis', 'vin', 'motor', 'modelo')
    
    # Campos de solo lectura
    readonly_fields = ('etiqueta', 'fecha_registro')
    
    # Autocompletar para ForeignKeys
    autocomplete_fields = ('marca', 'impresora')
    
    # Organización del formulario
    fieldsets = (
        ('Información Principal', {
            'fields': ('etiqueta', 'marca', 'impresora')
        }),
        ('Detalles del Vehículo', {
            'fields': ('anio', 'chasis', 'vin', 'motor', 'color', 'modelo', 'lote'),
            'description': 'Complete todos los datos del vehículo'
        }),
        ('Registro del Sistema', {
            'fields': ('fecha_registro',),
            'classes': ('collapse',)
        }),
    )
    
    # Acciones personalizadas
    actions = ['regenerar_etiquetas']
    
    def regenerar_etiquetas(self, request, queryset):
        """Regenera etiquetas para los vehículos seleccionados"""
        from .models import ContadorEtiqueta
        
        regenerados = 0
        for vehiculo in queryset:
            if vehiculo.marca and vehiculo.marca.agencia:
                vehiculo.etiqueta = ContadorEtiqueta.obtener_siguiente(
                    vehiculo.marca.agencia,
                    vehiculo.marca
                )
                vehiculo.save()
                regenerados += 1
        
        self.message_user(
            request, 
            f'✅ Etiquetas regeneradas para {regenerados} vehículo(s).'
        )
    
    regenerar_etiquetas.short_description = "🔄 Regenerar etiquetas seleccionadas"
    
    # Personalizar el ícono en el admin (opcional, requiere CSS)
    class Media:
        css = {
            'all': ('admin/css/custom.css',)
        }


@admin.register(ContadorEtiqueta)
class ContadorEtiquetaAdmin(admin.ModelAdmin):
    list_display = ('agencia', 'marca', 'ultimo_numero', 'formato_etiqueta')
    list_filter = ('agencia', 'marca')
    readonly_fields = ('ultimo_numero',)
    search_fields = ('agencia__nombre', 'marca__nombre')
    
    def formato_etiqueta(self, obj):
        """Muestra el formato de etiqueta que genera"""
        numero = str(obj.ultimo_numero + 1).zfill(6)
        return f"{obj.agencia.codigo}-{obj.marca.codigo}-{numero}"
    formato_etiqueta.short_description = "Próxima etiqueta"
    
    # No permitir crear ni eliminar contadores manualmente
    def has_add_permission(self, request):
        return False
    
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ExportacionExcel)
class ExportacionExcelAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'total_registros', 'nombre_archivo')
    readonly_fields = ('fecha', 'archivo', 'total_registros')
    ordering = ('-fecha',)
    
    def nombre_archivo(self, obj):
        """Muestra solo el nombre del archivo, no la ruta completa"""
        if obj.archivo:
            return obj.archivo.name.split('/')[-1]
        return "Sin archivo"
    nombre_archivo.short_description = "Archivo"
    
    # No permitir crear, modificar ni eliminar exportaciones manualmente
    def has_add_permission(self, request):
        return False
    
    def has_change_permission(self, request, obj=None):
        return False
    
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SecuenciaExportacion)
class SecuenciaExportacionAdmin(admin.ModelAdmin):
    list_display = ('id', 'ultimo_numero')
    readonly_fields = ('ultimo_numero',)
    
    def has_add_permission(self, request):
        return False
    
    def has_change_permission(self, request, obj=None):
        return False
    
    def has_delete_permission(self, request, obj=None):
        return False