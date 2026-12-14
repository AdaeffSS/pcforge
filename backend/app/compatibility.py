"""Проверки совместимости комплектующих по данным каталога."""
from .schemas import BuildCheck, ComponentOut


def check_compatibility(components: list[ComponentOut]) -> BuildCheck:
    parts = {item.category: item for item in components}
    cpu, motherboard, ram, gpu, psu, case, cooler = (
        parts.get(category) for category in ("cpu", "motherboard", "ram", "gpu", "psu", "case", "cooler")
    )
    errors, warnings = [], []
    power = sum(item.power or 0 for item in (cpu, gpu) if item) + (100 if parts else 0)

    if cpu and motherboard and cpu.socket and motherboard.socket and cpu.socket != motherboard.socket:
        errors.append(f"Сокет не совпадает: {cpu.socket} и {motherboard.socket}")
    if ram and motherboard and ram.ram_type and motherboard.ram_type and ram.ram_type != motherboard.ram_type:
        errors.append(f"Плата поддерживает {motherboard.ram_type}, а выбрана память {ram.ram_type}")
    if motherboard and case and motherboard.form_factor and case.form_factor:
        if case.form_factor != "ATX" and motherboard.form_factor != "mATX":
            errors.append(f"Плата {motherboard.form_factor} не поместится в корпус {case.form_factor}")
    if gpu and case and gpu.gpu_length is not None and case.gpu_length is not None:
        if gpu.gpu_length > case.gpu_length:
            errors.append(f"Видеокарта {gpu.gpu_length} мм длиннее допустимых {case.gpu_length} мм")
    if psu and psu.power is not None:
        if psu.power < power:
            errors.append(f"Блок питания {psu.power} Вт слабее потребления ≈ {power} Вт")
        elif psu.power * 10 < power * 13:
            warnings.append(f"Блок питания {psu.power} Вт — запас меньше 30 % (нужно ≈ {power} Вт)")
    if cpu and cooler and cpu.power is not None and cooler.power is not None and cooler.power < cpu.power:
        warnings.append(f"Кулер ({cooler.power} Вт) слабее тепловыделения процессора ({cpu.power} Вт)")

    missing = [title for category, title in (
        ("cpu", "процессор"), ("motherboard", "материнская плата"), ("ram", "оперативная память"),
        ("gpu", "видеокарта"), ("storage", "накопитель"), ("psu", "блок питания"),
        ("case", "корпус"), ("cooler", "охлаждение"),
    ) if category not in parts]
    if missing:
        warnings.append(f"Не выбрано: {', '.join(missing)}")

    return BuildCheck(total_price=sum(item.price for item in components), power=power, errors=errors, warnings=warnings)
