"""Pronunciation-only adaptation; never changes model output or control decisions."""
import re
def tts_text(text):
 text=re.sub(r'(?<![A-Za-z])TV(?![A-Za-z])|티브이|티비','텔레비전',text,flags=re.IGNORECASE)

 particles={'를':'을','는':'은','가':'이','와':'과','로':'으로'}
 return re.sub(r'텔레비전(를|는|가|와|로)',lambda m:'텔레비전'+particles[m[1]],text)
