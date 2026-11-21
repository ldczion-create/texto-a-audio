"""Las 50 voces de la app: 25 de mujer y 25 de hombre.

Son las 45 voces en español de Edge (22 países) más 5 voces «multilingües» (hablan español aunque su
idioma de origen sea otro) para que queden parejas: 2 de mujer y 3 de hombre, elegidas porque fueron las
que mejor pronunciaron el español en la prueba con reconocimiento de voz (ver README, «Voces»).

Orden: Uruguay y Argentina primero, después los países en orden alfabético y al final las multilingües;
en cada país, primero la voz de mujer.
"""

# (id de Edge, nombre, "mujer"/"hombre", origen)
_LISTA = [
    ("es-UY-ValentinaNeural", "Valentina", "mujer", "Uruguay"),
    ("es-UY-MateoNeural", "Mateo", "hombre", "Uruguay"),
    ("es-AR-ElenaNeural", "Elena", "mujer", "Argentina"),
    ("es-AR-TomasNeural", "Tomás", "hombre", "Argentina"),
    ("es-BO-SofiaNeural", "Sofía", "mujer", "Bolivia"),
    ("es-BO-MarceloNeural", "Marcelo", "hombre", "Bolivia"),
    ("es-CL-CatalinaNeural", "Catalina", "mujer", "Chile"),
    ("es-CL-LorenzoNeural", "Lorenzo", "hombre", "Chile"),
    ("es-CO-SalomeNeural", "Salomé", "mujer", "Colombia"),
    ("es-CO-GonzaloNeural", "Gonzalo", "hombre", "Colombia"),
    ("es-CR-MariaNeural", "María", "mujer", "Costa Rica"),
    ("es-CR-JuanNeural", "Juan", "hombre", "Costa Rica"),
    ("es-CU-BelkysNeural", "Belkys", "mujer", "Cuba"),
    ("es-CU-ManuelNeural", "Manuel", "hombre", "Cuba"),
    ("es-EC-AndreaNeural", "Andrea", "mujer", "Ecuador"),
    ("es-EC-LuisNeural", "Luis", "hombre", "Ecuador"),
    ("es-SV-LorenaNeural", "Lorena", "mujer", "El Salvador"),
    ("es-SV-RodrigoNeural", "Rodrigo", "hombre", "El Salvador"),
    ("es-ES-ElviraNeural", "Elvira", "mujer", "España"),
    ("es-ES-XimenaNeural", "Ximena", "mujer", "España"),
    ("es-ES-AlvaroNeural", "Álvaro", "hombre", "España"),
    ("es-US-PalomaNeural", "Paloma", "mujer", "Estados Unidos"),
    ("es-US-AlonsoNeural", "Alonso", "hombre", "Estados Unidos"),
    ("es-GT-MartaNeural", "Marta", "mujer", "Guatemala"),
    ("es-GT-AndresNeural", "Andrés", "hombre", "Guatemala"),
    ("es-GQ-TeresaNeural", "Teresa", "mujer", "Guinea Ecuatorial"),
    ("es-GQ-JavierNeural", "Javier", "hombre", "Guinea Ecuatorial"),
    ("es-HN-KarlaNeural", "Karla", "mujer", "Honduras"),
    ("es-HN-CarlosNeural", "Carlos", "hombre", "Honduras"),
    ("es-MX-DaliaNeural", "Dalia", "mujer", "México"),
    ("es-MX-JorgeNeural", "Jorge", "hombre", "México"),
    ("es-NI-YolandaNeural", "Yolanda", "mujer", "Nicaragua"),
    ("es-NI-FedericoNeural", "Federico", "hombre", "Nicaragua"),
    ("es-PA-MargaritaNeural", "Margarita", "mujer", "Panamá"),
    ("es-PA-RobertoNeural", "Roberto", "hombre", "Panamá"),
    ("es-PY-TaniaNeural", "Tania", "mujer", "Paraguay"),
    ("es-PY-MarioNeural", "Mario", "hombre", "Paraguay"),
    ("es-PE-CamilaNeural", "Camila", "mujer", "Perú"),
    ("es-PE-AlexNeural", "Alex", "hombre", "Perú"),
    ("es-PR-KarinaNeural", "Karina", "mujer", "Puerto Rico"),
    ("es-PR-VictorNeural", "Víctor", "hombre", "Puerto Rico"),
    ("es-DO-RamonaNeural", "Ramona", "mujer", "República Dominicana"),
    ("es-DO-EmilioNeural", "Emilio", "hombre", "República Dominicana"),
    ("es-VE-PaolaNeural", "Paola", "mujer", "Venezuela"),
    ("es-VE-SebastianNeural", "Sebastián", "hombre", "Venezuela"),
]

# Elegidas entre las 10 multilingües de Edge (prueba del 2026-11-21 con faster-whisper «small»):
# todas leyeron el español sin errores en un texto común; en uno difícil (rr, ñ, ll, j) rindieron igual
# que las nativas. Se tomaron las de menor error y mayor confianza del reconocedor; se descartaron
# Andrew (confianza más baja) y Thalita (la única con error en el texto común).
MULTILINGUES = [
    # (id, nombre, género, país de origen de la voz)
    ("en-US-AvaMultilingualNeural", "Ava", "mujer", "EE. UU."),
    ("en-US-EmmaMultilingualNeural", "Emma", "mujer", "EE. UU."),
    ("en-US-BrianMultilingualNeural", "Brian", "hombre", "EE. UU."),
    ("it-IT-GiuseppeMultilingualNeural", "Giuseppe", "hombre", "Italia"),
    ("ko-KR-HyunsuMultilingualNeural", "Hyunsu", "hombre", "Corea"),
]

for _id, _nombre, _genero, _origen in MULTILINGUES:
    _LISTA.append((_id, _nombre, _genero, f"multilingüe ({_origen})"))


def etiqueta(nombre: str, genero: str, origen: str) -> str:
    return f"{nombre} — {genero}, {origen}"


# etiqueta que se ve en la lista -> id de Edge (el orden del dict es el de la lista)
VOCES = {etiqueta(n, g, o): i for i, n, g, o in _LISTA}
# etiqueta -> nombre (para que «Probar voz» se presente: «Hola, soy Valentina…»)
NOMBRES = {etiqueta(n, g, o): n for i, n, g, o in _LISTA}
GENERO = {etiqueta(n, g, o): g for i, n, g, o in _LISTA}
