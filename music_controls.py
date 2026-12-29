"""Offline musical guidance and take selection; no models or network clients."""
import secrets
KEYS=['']+[f'{note} {scale}' for scale in ['major','minor'] for note in ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']]
PRESETS={
 'Custom':None,
 'Heavy atmospheric rock':'Heavy atmospheric alternative rock: dense layered distorted guitars, deep controlled bass, punchy organic drums, spacious dark ambience, wide guitars, centered low end and powerful dynamics.',
 'Grunge / alternative rock':'Raw expressive alternative rock: thick guitar riffs, warm tube distortion, live organic drums, strong melodic bass, room ambience and dynamic quiet-to-loud transitions.',
 'Shoegaze / dream rock':'Dreamy shoegaze rock: lush layered guitars, hazy modulation, spacious reverb, warm bass, steady organic drums and an immersive wide stereo image.',
 'Tight modern metal':'Tight modern metal: precise heavy guitars, controlled bass, punchy kick and snare, clear attack, focused low end and polished powerful production.',
 'Warm acoustic':'Warm intimate acoustic production: natural acoustic guitars, rounded bass, restrained organic percussion, detailed transients, gentle room ambience and open dynamics.',
 'Cinematic ambient':'Cinematic ambient instrumental: evolving atmospheric textures, spacious guitar layers, subtle low-frequency movement, restrained percussion and gradual dynamic development.',
 'Clean studio production':'Detailed balanced instrumental production: clear guitar articulation, controlled bass, natural punchy drums, restrained ambience, wide stereo separation and preserved musical dynamics.'}

def next_seed(previous):
    seed=secrets.randbits(31)
    while seed==previous:seed=secrets.randbits(31)
    return seed

def validate_music_controls(request):
    seed=request.get('seed',20261114);bpm=request.get('bpm',0);key=request.get('keyscale','')
    if isinstance(seed,bool) or not isinstance(seed,int) or not 0<=seed<=2147483647:
        raise ValueError('Invalid take seed.')
    if isinstance(bpm,bool) or not isinstance(bpm,int) or not 0<=bpm<=300:
        raise ValueError('Choose Auto tempo or 1–300 BPM.')
    if key not in KEYS:raise ValueError('Choose Auto key or a supported major/minor key.')
    return seed,bpm,key
