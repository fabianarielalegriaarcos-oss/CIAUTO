# vehiculos/utils/qr_generator.py
"""
Servicio para generar códigos QR de vehículos
"""
import qrcode
from qrcode.constants import ERROR_CORRECT_H
import io
import base64
import json
from django.core.files.base import ContentFile
from django.conf import settings
import os

class QRGenerator:
    """Servicio para generar códigos QR de vehículos"""
    
    @staticmethod
    def generar_qr(vehiculo):
        """
        Genera un código QR para un vehículo en formato base64
        
        Args:
            vehiculo: Instancia del modelo Vehiculo
            
        Returns:
            str: Imagen QR en formato base64 (data:image/png;base64,...)
        """
        # Datos que se codificarán en el QR
        data = {
            'id': vehiculo.id,
            'etiqueta': vehiculo.etiqueta,
            'vin': vehiculo.vin,
            'marca': vehiculo.marca.nombre if vehiculo.marca else '',
            'modelo': vehiculo.modelo,
            'anio': vehiculo.anio,
            'color': vehiculo.color,
            'motor': vehiculo.motor,
            'url': f"/vehiculos/{vehiculo.id}/"
        }
        
        # Convertir a string JSON para el QR
        qr_data = json.dumps(data, ensure_ascii=False)
        
        # Crear el QR
        qr = qrcode.QRCode(
            version=4,  # Tamaño del QR (1-40)
            error_correction=ERROR_CORRECT_H,  # Alta corrección de errores
            box_size=8,  # Tamaño de cada caja
            border=2,  # Borde en cajas
        )
        qr.add_data(qr_data)
        qr.make(fit=True)
        
        # Crear imagen con colores CIAUTO
        img = qr.make_image(fill_color="#2A4A6A", back_color="white")
        
        # Guardar en buffer
        buffer = io.BytesIO()
        img.save(buffer, format='PNG')
        buffer.seek(0)
        
        # Retornar como base64 para usar en HTML
        img_base64 = base64.b64encode(buffer.getvalue()).decode('utf-8')
        
        return f"data:image/png;base64,{img_base64}"
    
    @staticmethod
    def generar_y_guardar_qr(vehiculo):
        """
        Genera y guarda el QR como archivo en el modelo Vehiculo
        (Requiere agregar un campo QR en el modelo)
        """
        from django.core.files.base import ContentFile
        import json
        
        data = {
            'id': vehiculo.id,
            'etiqueta': vehiculo.etiqueta,
            'vin': vehiculo.vin,
            'marca': vehiculo.marca.nombre if vehiculo.marca else '',
            'modelo': vehiculo.modelo,
            'anio': vehiculo.anio,
            'color': vehiculo.color,
            'motor': vehiculo.motor,
        }
        
        qr_data = json.dumps(data, ensure_ascii=False)
        
        qr = qrcode.QRCode(
            version=4,
            error_correction=ERROR_CORRECT_H,
            box_size=8,
            border=2,
        )
        qr.add_data(qr_data)
        qr.make(fit=True)
        
        img = qr.make_image(fill_color="#2A4A6A", back_color="white")
        
        buffer = io.BytesIO()
        img.save(buffer, format='PNG')
        
        # Guardar en el campo FileField
        filename = f"qr_{vehiculo.etiqueta.replace('-', '_')}.png"
        vehiculo.qr_code.save(filename, ContentFile(buffer.getvalue()), save=True)
        
        return vehiculo.qr_code.url
    
    @staticmethod
    def generar_qr_para_etiqueta(etiqueta, datos_extra=None):
        """
        Genera QR a partir de una etiqueta sin necesidad de tener el vehículo en BD
        Útil para etiquetas físicas
        """
        data = {
            'etiqueta': etiqueta,
            'url': f"/vehiculos/etiqueta/{etiqueta}/",
        }
        if datos_extra:
            data.update(datos_extra)
        
        qr_data = json.dumps(data, ensure_ascii=False)
        
        qr = qrcode.QRCode(
            version=4,
            error_correction=ERROR_CORRECT_H,
            box_size=8,
            border=2,
        )
        qr.add_data(qr_data)
        qr.make(fit=True)
        
        img = qr.make_image(fill_color="#2A4A6A", back_color="white")
        
        buffer = io.BytesIO()
        img.save(buffer, format='PNG')
        buffer.seek(0)
        
        img_base64 = base64.b64encode(buffer.getvalue()).decode('utf-8')
        return f"data:image/png;base64,{img_base64}"