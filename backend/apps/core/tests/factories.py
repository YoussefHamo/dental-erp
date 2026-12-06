from __future__ import annotations

import factory

from apps.core.models import Branch, Role, User

TEST_PASSWORD = "correct-horse-battery"  # noqa: S105 - test fixture, not a real credential


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    employee_id = factory.Sequence(lambda n: f"EMP-{1000 + n}")
    username = factory.LazyAttribute(lambda o: o.employee_id)
    full_name = factory.Sequence(lambda n: f"Staff {n}")
    role = factory.LazyFunction(lambda: Role.objects.get(code="reception"))
    password = factory.PostGenerationMethodCall("set_password", TEST_PASSWORD)

    @factory.post_generation
    def branches(self, create, extracted, **kwargs):
        if not create:
            return
        if extracted:
            self.branches.set(Branch.objects.filter(code__in=extracted))
        self.save()  # persists the hashed password set by the declaration above
