"""Release-installed modules implement the small, stable Module interface."""
import importlib
import pkgutil
import re
import string


class ValidationError(ValueError):
    pass


class Module:
    id = ''
    name = ''
    description = ''
    order = 50
    enabled = False
    fields = []
    template_fields = ('kullanici', 'klan', 'oda', 'sira')

    def defaults(self):
        values = {f['key']: f['default'] for f in self.fields}
        values.update({f['names_key']: {} for f in self.fields if 'names_key' in f})
        return values

    def validate(self, data):
        if not isinstance(data, dict):
            raise ValidationError('Ayarlar nesne olmalı.')
        result = {}
        for field in self.fields:
            key = field['key']
            value = data.get(key, field['default'])
            kind = field['type']
            if kind in ('number', 'channel'):
                if isinstance(value, bool):
                    raise ValidationError(field['label'] + ': sayı gerekli.')
                try:
                    value = int(value)
                except (ValueError, TypeError):
                    raise ValidationError(field['label'] + ': sayı gerekli.')
                if not field.get('min', 0) <= value <= field.get('max', 10000000):
                    raise ValidationError(field['label'] + ': sınır dışında.')
            elif kind == 'boolean':
                if not isinstance(value, bool):
                    raise ValidationError(field['label'] + ': açık veya kapalı seçilmeli.')
            elif kind == 'choice':
                if value not in {option['value'] for option in field['options']}:
                    raise ValidationError(field['label'] + ': geçerli bir seçenek seçin.')
            elif kind in ('groups', 'channels', 'uids'):
                if not isinstance(value, list) or len(value) > 500:
                    raise ValidationError(field['label'] + ': liste gerekli.')
                if kind in ('groups', 'channels'):
                    try:
                        value = list(dict.fromkeys(int(v) for v in value if int(v) > 0))
                    except (ValueError, TypeError):
                        raise ValidationError('Grup numaraları geçersiz.')
                elif any(not isinstance(v, str) or len(v) > 100 for v in value):
                    raise ValidationError('Kullanıcı kimlikleri geçersiz.')
            elif kind in ('routes', 'announcements', 'bots'):
                limit = 1000 if kind == 'bots' else 100
                if not isinstance(value, list) or len(value) > limit:
                    raise ValidationError(f'En fazla {limit} kayıt kullanılabilir.')
                value = self.validate_list(kind, value)
            else:
                if not isinstance(value, str) or len(value) > field.get('max', 900):
                    raise ValidationError(field['label'] + ': metin çok uzun veya geçersiz.')
                if kind == 'template':
                    try:
                        for _, name, spec, conv in string.Formatter().parse(value):
                            if name is not None and (name not in self.template_fields or spec or conv):
                                raise ValueError()
                    except ValueError:
                        raise ValidationError('Mesaj alanları: ' + ', '.join('{' + key + '}' for key in self.template_fields))
            if 'names_key' in field:
                names = data.get(field['names_key'], {})
                if not isinstance(names, dict) or len(names) > 500:
                    raise ValidationError('Kişi isimleri listesi geçersiz.')
                if kind == 'uids':
                    value = list(dict.fromkeys(uid.strip() for uid in value if uid.strip()))
                else:
                    value = value.strip()
                labels = {}
                for uid in value if kind == 'uids' else [value]:
                    label = names.get(uid, '')
                    if not isinstance(label, str) or len(label) > 100 or any(ord(c) < 32 for c in label):
                        raise ValidationError('Kişi ismi tek satır ve en fazla 100 karakter olmalı.')
                    if label.strip():
                        labels[uid] = label.strip()
                result[field['names_key']] = labels
            result[key] = value
        return result

    def validate_list(self, kind, value):
        return value

    def process(self, ctx, settings):
        pass

    def public(self, state):
        return dict(id=self.id, name=self.name, description=self.description, order=self.order,
                    fields=self.fields, enabled=state['enabled'], config=state['config'])


def load_modules():
    from . import modules
    result = {}
    for entry in pkgutil.iter_modules(modules.__path__):
        if entry.name.startswith('_'):
            continue
        instance = getattr(importlib.import_module(f'{modules.__name__}.{entry.name}'), 'MODULE', None)
        if not isinstance(instance, Module) or not re.fullmatch(r'[a-z][a-z0-9_]{1,40}', instance.id):
            raise RuntimeError('Geçersiz modül: ' + entry.name)
        if instance.id in result:
            raise RuntimeError('Yinelenen modül kimliği: ' + instance.id)
        result[instance.id] = instance
    return dict(sorted(result.items(), key=lambda item: item[1].order))


def field(key, label, kind, default, **extra):
    return dict(key=key, label=label, type=kind, default=default, **extra)
