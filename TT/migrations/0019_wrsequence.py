from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("TT", "0018_wrbalancesnapshot"),
    ]

    operations = [
        migrations.CreateModel(
            name="WRSequence",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("year", models.IntegerField(unique=True)),
                ("last_number", models.IntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "WR Sequence",
                "verbose_name_plural": "WR Sequences",
            },
        ),
    ]

