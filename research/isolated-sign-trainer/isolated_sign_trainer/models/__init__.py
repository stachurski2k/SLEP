"""Enkodery czasowe skopiowane bez zmian z research/test_version/Models.

Nazwy klas i atrybutów (np. ``lstm``, ``gru``, ``transformer``) muszą zostać takie same, żeby
checkpointy z test_version i z tego pakietu ładowały się w obu miejscach oraz w model-service.
"""
from isolated_sign_trainer.models.bigru import BiGRUEncoder
from isolated_sign_trainer.models.bilstm import BiLSTMEncoder
from isolated_sign_trainer.models.gru import GRUEncoder
from isolated_sign_trainer.models.lstm import LSTMEncoder
from isolated_sign_trainer.models.transformer import TransformerEncoder

MODELS: dict[str, type] = {
    "transformer": TransformerEncoder,
    "lstm": LSTMEncoder,
    "bilstm": BiLSTMEncoder,
    "gru": GRUEncoder,
    "bigru": BiGRUEncoder,
}


def model_class(name: str) -> type:
    try:
        return MODELS[name]
    except KeyError:
        raise ValueError(f"Nieznany model {name!r}; dostępne: {', '.join(MODELS)}") from None


def model_name(cls: type) -> str:
    for name, candidate in MODELS.items():
        if candidate is cls:
            return name
    raise ValueError(f"Nieznana klasa modelu {cls.__name__}")
