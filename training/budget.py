"""Shared, bounded CPU training budget. More time also permits more passes."""
DEFAULT_MINUTES=25
MIN_MINUTES=10
MAX_MINUTES=120

def training_budget(minutes=DEFAULT_MINUTES):
    if isinstance(minutes,bool) or not isinstance(minutes,int) or not MIN_MINUTES<=minutes<=MAX_MINUTES or minutes%5:
        raise ValueError('Choose 10–120 training minutes, in five-minute steps.')
    return {'minutes':minutes,'limit_seconds':minutes*60,'epochs':minutes//5}
