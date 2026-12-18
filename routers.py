class AppDatabaseRouter:
    # Приложения, которые должны использовать свои собственные БД
    subject_apps = {
        'astronomy': 'astronomy_db',
        'biology': 'biology_db',
        'physics': 'physics_db',
        'geography': 'geography_db',
    }

    def _get_target_db(self, app_label):
        """Возвращает название БД для приложения или None."""
        for app_name, db_name in self.subject_apps.items():
            if app_label == f'subject.{app_name}' or app_label == app_name:
                return db_name
        return None

    def db_for_read(self, model, **hints):
        return self._get_target_db(model._meta.app_label)

    def db_for_write(self, model, **hints):
        return self._get_target_db(model._meta.app_label)

    def allow_relation(self, obj1, obj2, **hints):
        # Разрешаем связи только между моделями в одной БД
        db1 = self._get_target_db(obj1._meta.app_label)
        db2 = self._get_target_db(obj2._meta.app_label)
        if db1 and db2 and db1 == db2:
            return True
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        target_db = self._get_target_db(app_label)
        if target_db:
            # Миграции предметных приложений идут только в их БД
            return db == target_db
        # Все остальные приложения (django.contrib.auth, sessions, tasks и т.д.) мигрируют только в default
        return db == 'default'