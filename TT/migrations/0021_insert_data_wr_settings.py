from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('TT', '0020_wrusersequence'),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
            INSERT INTO "TT_workremotesettings" 
            VALUES (1, 2, 'Current Month Only', 5, 'Thursday', '23:59:00', '08:00:00', TRUE, TRUE, 5, '2026-02-18', 'No - Cannot use future days');
            """,
            reverse_sql="""
            DELETE FROM "TT_workremotesettings" WHERE id = 1;
            """
        ),
    ]