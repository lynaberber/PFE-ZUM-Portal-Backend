from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("TT", "0017_alter_tt_reason"),
        ("authentication", "0017_alter_role_name"),
    ]

    operations = [
        migrations.CreateModel(
            name="WRBalanceSnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("balance", models.FloatField(default=0.0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="wr_balance_snapshot",
                        to="authentication.user",
                    ),
                ),
            ],
            options={
                "verbose_name": "WR Balance Snapshot",
                "verbose_name_plural": "WR Balance Snapshots",
            },
        ),
    ]
