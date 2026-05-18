from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("TT", "0019_wrsequence"),
        ("authentication", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="WRUserSequence",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("year", models.IntegerField()),
                ("last_number", models.IntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="wr_sequences", to="authentication.user")),
            ],
            options={
                "verbose_name": "WR User Sequence",
                "verbose_name_plural": "WR User Sequences",
                "unique_together": {("user", "year")},
            },
        ),
    ]

