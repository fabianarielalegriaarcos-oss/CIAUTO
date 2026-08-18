from django.db import models

# =====================================================
# AGENCIAS (Ambacar, Upamekano, etc)
# =====================================================
class Agencia(models.Model):
    nombre = models.CharField(max_length=100)
    codigo = models.CharField(max_length=10, unique=True)

    class Meta:
        ordering = ['nombre']

    def __str__(self):
        return f"{self.nombre} ({self.codigo})"


# =====================================================
# MARCAS (GWM, SWM, DFSK, KING LONG, etc)
# Cada marca pertenece a una agencia
# =====================================================
class Marca(models.Model):
    nombre = models.CharField(max_length=100)
    codigo = models.CharField(max_length=10)

    agencia = models.ForeignKey(
        Agencia,
        on_delete=models.CASCADE,
        related_name="marcas"
    )

    class Meta:
        unique_together = ('codigo', 'agencia')
        ordering = ['agencia', 'nombre']

    def __str__(self):
        return f"{self.nombre} - {self.agencia.nombre}"


# =====================================================
# IMPRESORAS (Importación de archivos desde correo)
# Cada archivo pertenece a una agencia
# =====================================================
class Impresora(models.Model):
    nombre_archivo = models.CharField(max_length=150)
    fecha_importacion = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=20, default="IMPORTADO")

    agencia = models.ForeignKey(
        Agencia,
        on_delete=models.CASCADE,
        related_name="impresoras"
    )

    class Meta:
        ordering = ['-fecha_importacion']

    def __str__(self):
        return f"{self.nombre_archivo} - {self.agencia.nombre}"


# =====================================================
# CONTADOR DE ETIQUETAS
# Controla el último número generado por Agencia + Marca
# Ejemplo: AMB-GWM-000001
# =====================================================
class ContadorEtiqueta(models.Model):
    agencia = models.ForeignKey(
        Agencia,
        on_delete=models.CASCADE
    )
    marca = models.ForeignKey(
        Marca,
        on_delete=models.CASCADE
    )
    ultimo_numero = models.IntegerField(default=0)

    class Meta:
        unique_together = ('agencia', 'marca')

    def __str__(self):
        return f"{self.agencia.codigo}-{self.marca.codigo} -> {self.ultimo_numero}"

    @classmethod
    def obtener_siguiente(cls, agencia, marca):
        """Devuelve la siguiente etiqueta (ej: AMB-GWM-000001) y actualiza el contador"""
        contador, _ = cls.objects.select_for_update().get_or_create(
            agencia=agencia,
            marca=marca,
            defaults={'ultimo_numero': 0}
        )
        contador.ultimo_numero += 1
        contador.save()
        numero = str(contador.ultimo_numero).zfill(6)
        return f"{agencia.codigo}-{marca.codigo}-{numero}"


# =====================================================
# VEHICULOS (TABLA PRINCIPAL)
# =====================================================
class Vehiculo(models.Model):
    impresora = models.ForeignKey(
        Impresora,
        on_delete=models.CASCADE,
        related_name="vehiculos"
    )
    marca = models.ForeignKey(
        Marca,
        on_delete=models.CASCADE,
        related_name="vehiculos"
    )
    etiqueta = models.CharField(max_length=50, unique=True)

    # Campos obligatorios para la importación CSV
    anio = models.PositiveSmallIntegerField(verbose_name="Año")  # 1900-2100
    vin = models.CharField(max_length=100, unique=True)           # VIN único
    motor = models.CharField(max_length=100, blank=False, null=False)
    color = models.CharField(max_length=50, blank=False, null=False)
    modelo = models.CharField(max_length=100, blank=False, null=False)

    # Campos opcionales
    chasis = models.CharField(max_length=100, blank=True, null=True)
    lote = models.CharField(max_length=50, blank=True, null=True)

    fecha_registro = models.DateTimeField(auto_now_add=True)

    # ============================================================
    # CAMPO QR AGREGADO - Código QR para el vehículo
    # ============================================================
    qr_code = models.ImageField(
        upload_to='qr_codes/',
        blank=True,
        null=True,
        verbose_name="Código QR"
    )
    # ============================================================

    class Meta:
        ordering = ['-fecha_registro']
        indexes = [
            models.Index(fields=['vin']),
            models.Index(fields=['etiqueta']),
        ]

    def __str__(self):
        return f"{self.etiqueta} - {self.marca.nombre}"


# =====================================================
# HISTORIAL DE EXPORTACIONES (Excel retorno a CAIMAN)
# =====================================================
class ExportacionExcel(models.Model):
    fecha = models.DateTimeField(auto_now_add=True)
    archivo = models.FileField(upload_to="exports/")
    total_registros = models.IntegerField()

    class Meta:
        ordering = ['-fecha']

    def __str__(self):
        return f"Exportación {self.fecha.strftime('%Y-%m-%d %H:%M')}"


# =====================================================
# SECUENCIA PARA NOMBRES DE ARCHIVOS DE EXPORTACIÓN
# =====================================================
class SecuenciaExportacion(models.Model):
    ultimo_numero = models.IntegerField(default=0)

    def __str__(self):
        return f"Secuencia exportación: {self.ultimo_numero}"

    @classmethod
    def obtener_siguiente(cls):
        sec, _ = cls.objects.select_for_update().get_or_create(id=1, defaults={'ultimo_numero': 0})
        sec.ultimo_numero += 1
        sec.save()
        return sec.ultimo_numero


# =====================================================
# INFORMACIÓN DIARIA DE TALLERES (OPCIONAL)
# =====================================================
class InfoDiariaTaller(models.Model):
    ESTADOS = [
        ('ACTIVO', 'Activo'),
        ('INACTIVO', 'Inactivo'),
    ]
    
    marca = models.ForeignKey(
        Marca,
        on_delete=models.CASCADE,
        related_name='info_diaria',
        verbose_name="Marca/Taller"
    )
    fecha = models.DateField(verbose_name="Fecha")
    ingresos = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name="Ingresos del día"
    )
    servicios_realizados = models.PositiveIntegerField(
        default=0,
        verbose_name="Servicios realizados"
    )
    estado = models.CharField(
        max_length=10,
        choices=ESTADOS,
        default='ACTIVO',
        verbose_name="Estado"
    )
    observaciones = models.TextField(
        blank=True,
        null=True,
        verbose_name="Observaciones"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('marca', 'fecha')
        ordering = ['-fecha', 'marca__nombre']
        verbose_name = "Información Diaria de Taller"
        verbose_name_plural = "Información Diaria de Talleres"

    def __str__(self):
        return f"{self.marca.nombre} - {self.fecha}"