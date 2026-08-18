from django import forms
from .models import Agencia, Marca, Impresora, Vehiculo, Marca

# -------------------------------------------------
# AGENCIA
# -------------------------------------------------
class AgenciaForm(forms.ModelForm):
    class Meta:
        model = Agencia
        fields = ['nombre', 'codigo']


# -------------------------------------------------
# MARCA
# -------------------------------------------------
class MarcaForm(forms.ModelForm):
    class Meta:
        model = Marca
        fields = ['nombre', 'codigo', 'agencia']
        widgets = {
            'agencia': forms.Select(attrs={'class': 'form-control'}),
        }


# -------------------------------------------------
# IMPRESORA
# -------------------------------------------------
class ImpresoraForm(forms.ModelForm):
    class Meta:
        model = Impresora
        fields = ['nombre_archivo', 'agencia']
        # 'estado' y 'fecha_importacion' se asignan automáticamente


# -------------------------------------------------
# VEHÍCULO (para creación/edición manual)
# -------------------------------------------------



class VehiculoForm(forms.ModelForm):

    # 🔥 CLAVE: definir explícitamente el campo marca
    marca = forms.ModelChoiceField(
        queryset=Marca.objects.all(),
        empty_label="-- Seleccione una marca --",
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    class Meta:
        model = Vehiculo
        fields = ['marca', 'vin', 'modelo', 'motor', 'color', 'anio']

        widgets = {
            'vin': forms.TextInput(attrs={
                'placeholder': 'Ej: JH4KA7660LC123456',
                'class': 'form-control'
            }),
            'modelo': forms.TextInput(attrs={
                'placeholder': 'Ej: Civic',
                'class': 'form-control'
            }),
            'motor': forms.TextInput(attrs={
                'placeholder': 'Ej: 1.5',
                'class': 'form-control'
            }),
            'color': forms.TextInput(attrs={
                'placeholder': 'Ej: Blanco',
                'class': 'form-control'
            }),
            'anio': forms.NumberInput(attrs={
                'placeholder': 'Ej: 2022',
                'min': 1900,
                'max': 2100,
                'class': 'form-control'
            }),
        }

        help_texts = {
            'marca': 'Seleccione la marca del vehículo',
            'vin': 'Número de identificación del vehículo (VIN único)',
            'anio': 'Año de fabricación (4 dígitos)',
        }

    # 🔒 VALIDACIÓN DE VIN
    def clean_vin(self):
        vin = self.cleaned_data.get('vin')

        if not vin:
            return vin

        vin = vin.upper().strip()

        # Validar longitud VIN (17 caracteres)
        if len(vin) != 17:
            raise forms.ValidationError('El VIN debe tener exactamente 17 caracteres.')

        # Validar caracteres prohibidos
        if any(c in vin for c in ['I', 'O', 'Q']):
            raise forms.ValidationError('El VIN no puede contener I, O o Q.')

        # Validar duplicados
        qs = Vehiculo.objects.filter(vin=vin)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise forms.ValidationError('Ya existe un vehículo con este VIN.')

        return vin

    # 🔒 VALIDACIÓN DEL AÑO
    def clean_anio(self):
        anio = self.cleaned_data.get('anio')

        if anio < 1900 or anio > 2100:
            raise forms.ValidationError('Ingrese un año válido.')

        return anio


# -------------------------------------------------
# IMPORTACIÓN MASIVA POR CSV
# -------------------------------------------------
class ImportarVehiculosForm(forms.Form):
    agencia = forms.ModelChoiceField(
        queryset=Agencia.objects.all(),
        label='Agencia',
        empty_label="Seleccione una agencia"
    )
    marca = forms.ModelChoiceField(
        queryset=Marca.objects.all(),
        label='Marca',
        empty_label="Seleccione una marca"
    )
    archivo = forms.FileField(
        label='Archivo CSV',
        help_text='Columnas requeridas: VIN, MODELO, MOTOR, COLOR, AÑO'
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Filtrar marcas según la agencia seleccionada (para usabilidad)
        if 'agencia' in self.data:
            try:
                agencia_id = int(self.data.get('agencia'))
                self.fields['marca'].queryset = Marca.objects.filter(agencia_id=agencia_id)
            except (ValueError, TypeError):
                pass