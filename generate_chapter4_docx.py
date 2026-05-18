from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape

OUT = Path("Chapitre_4_Sprint_2_Gestion_conges_teletravail.docx")
NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def x(text):
    return escape(str(text)).replace("\n", "<w:br/>")


def p(text="", style=None, bold=False, italic=False, size=None, color=None, align=None):
    ppr = ""
    if style or align:
        vals = []
        if style:
            vals.append(f'<w:pStyle w:val="{style}"/>')
        if align:
            vals.append(f'<w:jc w:val="{align}"/>')
        ppr = "<w:pPr>" + "".join(vals) + "</w:pPr>"
    rpr = []
    if bold:
        rpr.append("<w:b/>")
    if italic:
        rpr.append("<w:i/>")
    if size:
        rpr.append(f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
    if color:
        rpr.append(f'<w:color w:val="{color}"/>')
    rpr = "<w:rPr>" + "".join(rpr) + "</w:rPr>" if rpr else ""
    return f'<w:p>{ppr}<w:r>{rpr}<w:t xml:space="preserve">{x(text)}</w:t></w:r></w:p>'


def bullet(text):
    return p("• " + text)


def table(headers, rows):
    cols = len(headers)
    xml = ['<w:tbl>']
    xml.append(
        '<w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="0" w:type="auto"/>'
        '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="1" '
        'w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr>'
    )
    xml.append("<w:tblGrid>" + "".join('<w:gridCol w:w="2400"/>' for _ in range(cols)) + "</w:tblGrid>")

    def cell(content, header=False):
        shading = '<w:shd w:fill="D9EAF7"/>' if header else ""
        return (
            '<w:tc><w:tcPr><w:tcW w:w="2400" w:type="dxa"/>'
            + shading
            + "</w:tcPr>"
            + p(content, bold=header)
            + "</w:tc>"
        )

    xml.append("<w:tr>" + "".join(cell(h, True) for h in headers) + "</w:tr>")
    for row in rows:
        xml.append("<w:tr>" + "".join(cell(c) for c in row) + "</w:tr>")
    xml.append("</w:tbl>")
    xml.append(p(""))
    return "".join(xml)


backlog = [
    ("US-01", "En tant qu’employé, je veux consulter mon solde afin de connaître mes droits disponibles avant de créer une demande.", "Récupérer le solde congé, le solde de récupération, le solde télétravail et le solde sortie depuis l’API /leaves/remain/<user_id>/. Afficher les soldes dans l’interface employé.", "Les soldes sont affichés correctement et mis à jour après approbation, annulation ou soumission.", "H"),
    ("US-02", "En tant qu’employé, je veux créer une demande de congé afin de l’enregistrer dans le système.", "Développer le formulaire de création. Charger les types de congés depuis /leaves/leave-types/. Envoyer la demande vers /leaves/create/. Enregistrer la demande avec le statut Draft.", "La demande est créée avec un identifiant LR-YYYY-NNNN et apparaît dans la liste de l’employé.", "H"),
    ("US-03", "En tant qu’employé, je veux choisir le type de congé afin d’appliquer les règles correspondantes.", "Gérer les types Emergency, Personal, Annual et Recovery. Appliquer les règles minDays, maxDays, noticePeriod et deadlineTime.", "Le système bloque les demandes qui ne respectent pas les règles du type sélectionné.", "H"),
    ("US-04", "En tant qu’employé, je veux que la durée du congé soit calculée automatiquement afin d’éviter les erreurs de saisie.", "Calculer les jours ouvrables entre la date de départ et la date de retour. Exclure les week-ends. Gérer la demi-journée Morning/Evening et la durée personnalisée par tranche de 0.25 jour.", "number_of_days est calculé automatiquement côté backend et affiché correctement côté frontend.", "H"),
    ("US-05", "En tant qu’employé, je veux ajouter une raison pour certains congés afin de justifier ma demande.", "Rendre le champ raison obligatoire pour Emergency Leave. Ajouter les informations complémentaires optionnelles.", "Une demande Emergency sans raison est refusée par le système.", "H"),
    ("US-06", "En tant qu’employé, je veux utiliser mon solde de récupération afin de consommer ce solde avant mon solde congé.", "Ajouter l’option use_recovery_balance. Afficher l’indicateur recovery. Déduire d’abord le solde récupération lors de l’approbation.", "Le solde récupération est déduit correctement et restauré en cas d’annulation.", "H"),
    ("US-07", "En tant qu’employé, je veux modifier une demande Draft ou Reopened afin de corriger les informations avant soumission.", "Développer l’édition via /leaves/edit/<id>/. Recalculer automatiquement la durée après modification.", "Seules les demandes Draft ou Reopened peuvent être modifiées.", "H"),
    ("US-08", "En tant qu’employé, je veux supprimer une demande Draft afin d’annuler une demande non soumise.", "Ajouter l’action de suppression via /leaves/delete/<id>/. Protéger les demandes non Draft.", "Une demande Draft est supprimée. Les identifiants LR ne sont pas réutilisés.", "M"),
    ("US-09", "En tant qu’employé, je veux soumettre une demande Draft afin de lancer le processus d’approbation.", "Appeler /leaves/submit/<id>/. Vérifier notice period, deadline, solde et conflit avec télétravail approuvé. Créer les approbateurs. Passer le statut à Pending.", "Une demande valide passe à Pending et devient visible pour les approbateurs.", "H"),
    ("US-10", "En tant qu’employé, je veux être averti si mon solde devient négatif afin de confirmer ou corriger ma demande.", "Calculer le solde projeté. Afficher une confirmation si nécessaire. Bloquer si la limite autorisée est dépassée.", "Le système affiche un avertissement avant soumission si le solde projeté est insuffisant.", "M"),
    ("US-11", "En tant qu’employé, je veux annuler un congé approuvé afin de libérer mon solde si la période n’a pas commencé.", "Implémenter /leaves/cancel/<id>/. Vérifier la deadline d’annulation. Restaurer les soldes.", "Un congé approuvé peut être annulé avant la limite autorisée et le solde est remboursé.", "H"),
    ("US-12", "En tant qu’employé, je veux suivre l’état de ma demande afin de connaître son avancement.", "Développer le Status Tracker via /leaves/tracker/<id>/. Afficher les approbateurs, leurs rôles, décisions et dates.", "Le suivi affiche les étapes Waiting, Pending, Approved ou Declined.", "H"),
    ("US-13", "En tant que responsable, je veux consulter les demandes de congé qui me concernent afin de les traiter.", "Charger /leaves/leaveapprovers/. Afficher la liste avec filtres année, mois, type, employé et recherche.", "Le responsable voit uniquement les demandes sur lesquelles il peut agir ou qu’il a déjà traitées.", "H"),
    ("US-14", "En tant que responsable, je veux approuver ou refuser une demande de congé afin de valider le processus RH.", "Envoyer la décision via PUT /leaves/leaveapprovers/. Ajouter un commentaire de décision. Mettre à jour la chaîne d’approbation.", "Une approbation active l’étape suivante ou approuve définitivement la demande. Un refus décline la demande.", "H"),
    ("US-15", "En tant qu’Admin/TM, je veux rouvrir une demande annulée ou refusée afin de permettre à l’employé de la corriger.", "Implémenter /leaves/reopen/<id>/. Ajouter une raison de réouverture. Passer la demande à Reopened.", "L’employé peut modifier puis resoumettre une demande rouverte.", "M"),
    ("US-16", "En tant qu’Admin/TM, je veux configurer les règles de congé afin d’adapter le processus aux règles RH.", "Développer l’interface Leave Settings. Modifier minDays, maxDays, firstApprover, secondApprover, finalApprover, noticePeriod, deadlineTime et isActive.", "Les changements sont enregistrés via /leaves/leave-types/<id>/ et appliqués aux nouvelles demandes.", "H"),
    ("US-17", "En tant qu’employé, je veux créer un plan de télétravail afin d’organiser mes jours de travail à distance.", "Développer le formulaire WR. Sélectionner les dates depuis le calendrier. Choisir Regular ou Emergency. Envoyer vers /tt/create/.", "Le plan est enregistré avec le statut Draft et un numéro WR par utilisateur.", "H"),
    ("US-18", "En tant qu’employé, je veux sélectionner plusieurs dates de télétravail afin de planifier une semaine ou plusieurs jours.", "Implémenter la sélection calendrier. Sauvegarder dates_details en JSON avec date et type de journée. Gérer Full Day, Morning et Evening.", "Le nombre de jours WR est calculé correctement selon les dates sélectionnées.", "H"),
    ("US-19", "En tant qu’employé, je veux soumettre un plan WR afin de le rendre visible aux responsables.", "Appeler /tt/edit/<id> avec le statut Submitted. Vérifier solde, deadlines, chevauchements et jours consécutifs.", "Le plan passe de Draft à Submitted si toutes les règles sont respectées.", "H"),
    ("US-20", "En tant qu’employé, je veux être bloqué si mon WR chevauche un congé approuvé afin d’éviter les conflits d’absence.", "Vérifier dans le backend les congés Approved sur les mêmes dates. Retourner un message d’erreur.", "La soumission WR est refusée si une date correspond à un congé approuvé.", "H"),
    ("US-21", "En tant qu’employé, je veux éviter les doublons de télétravail afin de ne pas réserver deux fois le même jour.", "Vérifier les chevauchements avec les WR existants Submitted, Closed ou Reopened.", "Le système bloque une date déjà utilisée dans un autre plan WR.", "H"),
    ("US-22", "En tant qu’employé, je veux annuler un plan WR afin de corriger mon planning avant la limite autorisée.", "Implémenter l’annulation avec le statut Canceled. Appliquer la règle d’annulation avant 08:30 le jour du WR.", "Un plan WR peut être annulé uniquement avant la deadline.", "M"),
    ("US-23", "En tant qu’employé, je veux modifier un plan Draft ou Reopened afin de corriger les dates ou le type.", "Développer l’édition WR. Recalculer number_of_days. Mettre à jour dates_details, remote_type, reason et notes.", "Les plans Draft et Reopened sont modifiables.", "H"),
    ("US-24", "En tant qu’employé, je veux supprimer un plan Draft ou Canceled afin de nettoyer ma liste.", "Ajouter suppression via /tt/delete/<id>. Réorganiser les numéros de séquence si nécessaire.", "Le plan est supprimé si son statut l’autorise.", "M"),
    ("US-25", "En tant que responsable, je veux consulter les plans WR des employés selon mon rôle afin de suivre mon équipe.", "Filtrer les plans selon Admin, Talent Manager, Resource Manager, PM, SM ou simple utilisateur. Utiliser /tt/ et /tt/scope-users/.", "Chaque rôle voit uniquement les plans autorisés par son périmètre.", "H"),
    ("US-26", "En tant que responsable, je veux rejeter ou rouvrir un plan WR afin de contrôler les demandes non conformes.", "Mettre à jour le statut Rejected ou Reopened. Exiger un commentaire manager.", "Une demande rejetée ou rouverte contient un commentaire obligatoire.", "H"),
    ("US-27", "En tant qu’Admin/TM, je veux configurer les règles WR afin de gérer les politiques de télétravail.", "Développer l’interface settings WR. Modifier default_days_per_week, rollover_policy, max_consecutive_days, submission_deadline_day, submission_deadline_time, emergency_wr_deadline et require_reason_emergency.", "Les paramètres sont sauvegardés via /tt/settings/ et appliqués aux validations backend/frontend.", "H"),
    ("US-28", "En tant que système, je veux fermer automatiquement les demandes expirées afin de garder les statuts cohérents.", "Fermer les congés ou WR dont la période est terminée. Mettre à jour les statuts Closed.", "Les anciennes demandes approuvées/soumises passent en Closed selon les règles du module.", "M"),
    ("US-29", "En tant qu’utilisateur, je veux filtrer et rechercher mes demandes afin de retrouver rapidement une information.", "Ajouter filtres année, mois, type, employé, statut et recherche texte dans les tableaux. Ajouter pagination et tri.", "Les tableaux restent lisibles et les résultats changent selon les filtres.", "M"),
    ("US-30", "En tant que système, je veux synchroniser les modules congé et télétravail afin d’éviter les incohérences RH.", "Vérifier conflit congé ↔ WR. Mettre à jour les soldes. Créer les présences Attendance lors d’un congé approuvé.", "Une absence approuvée est cohérente avec le planning télétravail et la présence.", "H"),
]

use_cases = [
    ("S’authentifier", [("Objectif", "Permettre à l’utilisateur d’accéder à la plateforme Zum Portal."), ("Acteur", "Tous les utilisateurs"), ("Préconditions", "L’utilisateur possède un compte valide."), ("Scénario nominal", "L’utilisateur saisit son e-mail et son mot de passe. Le système vérifie les informations et autorise l’accès à l’espace correspondant à son rôle."), ("Scénario alternatif", "Si les identifiants sont incorrects, le système affiche un message d’erreur."), ("Post-conditions", "L’utilisateur est connecté à l’application.")]),
    ("Gérer demande de Congés", [("Objectif", "Permettre à l’utilisateur de créer et soumettre une demande de congé."), ("Acteur", "Simple Utilisateur"), ("Préconditions", "L’utilisateur est authentifié."), ("Scénario nominal", "L’utilisateur accède à l’interface des congés, choisit le type de congé, saisit les dates, ajoute une raison si nécessaire, puis enregistre ou soumet la demande."), ("Scénario alternatif", "Si les champs sont invalides, si le solde est insuffisant ou si les règles du type de congé ne sont pas respectées, le système affiche un message d’erreur."), ("Post-conditions", "La demande est enregistrée avec le statut Draft ou Pending.")]),
    ("Gérer demande de TT", [("Objectif", "Permettre à l’utilisateur de créer et soumettre une demande de télétravail."), ("Acteur", "Simple Utilisateur"), ("Préconditions", "L’utilisateur est authentifié et possède un solde TT disponible."), ("Scénario nominal", "L’utilisateur sélectionne les dates de télétravail, choisit le type Regular ou Emergency, ajoute une raison si nécessaire, puis soumet la demande."), ("Scénario alternatif", "Si la demande dépasse le solde disponible, chevauche un congé approuvé ou dépasse la deadline, le système bloque la soumission."), ("Post-conditions", "La demande TT est enregistrée avec le statut Draft ou Submitted.")]),
    ("Gérer brouillon Congés", [("Objectif", "Modifier une demande de congé avant sa soumission."), ("Acteur", "Simple Utilisateur"), ("Préconditions", "La demande existe avec le statut Draft ou Reopened."), ("Scénario nominal", "L’utilisateur ouvre son brouillon, modifie le type, les dates, la durée ou les informations complémentaires, puis sauvegarde les changements."), ("Scénario alternatif", "Si la demande n’est plus modifiable, le système refuse l’opération."), ("Post-conditions", "Le brouillon est mis à jour.")]),
    ("Gérer brouillon TT", [("Objectif", "Modifier un plan de télétravail non encore soumis."), ("Acteur", "Simple Utilisateur"), ("Préconditions", "La demande TT possède le statut Draft ou Reopened."), ("Scénario nominal", "L’utilisateur modifie les dates sélectionnées, le type de télétravail, la raison ou les notes, puis sauvegarde."), ("Scénario alternatif", "Si les dates sont invalides ou déjà utilisées, le système affiche une erreur."), ("Post-conditions", "Le plan TT est mis à jour.")]),
    ("Supprimer les demandes de Congés", [("Objectif", "Supprimer une demande de congé non soumise."), ("Acteur", "Simple Utilisateur"), ("Préconditions", "La demande est au statut Draft."), ("Scénario nominal", "L’utilisateur sélectionne une demande Draft et confirme la suppression."), ("Scénario alternatif", "Si la demande est déjà soumise ou approuvée, la suppression est refusée."), ("Post-conditions", "La demande est supprimée du système.")]),
    ("Supprimer les demandes de TT", [("Objectif", "Supprimer une demande de télétravail autorisée."), ("Acteur", "Simple Utilisateur, Admin ou manager selon le statut"), ("Préconditions", "La demande TT est supprimable, par exemple Draft ou Canceled."), ("Scénario nominal", "L’utilisateur sélectionne le plan TT et confirme la suppression."), ("Scénario alternatif", "Si le statut ne permet pas la suppression, le système affiche un message d’erreur."), ("Post-conditions", "Le plan TT est supprimé ou masqué selon le rôle.")]),
    ("Vérifier les balances", [("Objectif", "Vérifier les soldes disponibles avant la soumission."), ("Acteur", "Simple Utilisateur"), ("Préconditions", "L’utilisateur est connecté."), ("Scénario nominal", "Le système affiche le solde congé, le solde de récupération et le solde TT. Avant la soumission, il calcule le solde projeté."), ("Scénario alternatif", "Si le solde est insuffisant, le système affiche un avertissement ou bloque la demande."), ("Post-conditions", "L’utilisateur connaît ses droits disponibles.")]),
    ("Suivre l’état des demandes", [("Objectif", "Permettre à l’utilisateur de suivre l’avancement de ses demandes."), ("Acteur", "Simple Utilisateur"), ("Préconditions", "L’utilisateur possède au moins une demande."), ("Scénario nominal", "L’utilisateur consulte la liste de ses demandes et visualise leur statut : Draft, Pending, Approved, Declined, Cancelled, Reopened, Closed pour les congés, ou Draft, Submitted, Rejected, Canceled, Reopened, Closed pour le TT."), ("Scénario alternatif", "Si aucune demande n’existe, la liste est vide."), ("Post-conditions", "L’état de chaque demande est visible.")]),
    ("Consulter la liste de détails", [("Objectif", "Afficher les informations détaillées d’une demande."), ("Acteur", "Simple Utilisateur, responsables, Admin"), ("Préconditions", "Une demande existe dans le système."), ("Scénario nominal", "L’utilisateur clique sur une demande et consulte ses dates, son type, sa durée, son statut, sa raison et les informations complémentaires."), ("Scénario alternatif", "Si la demande est introuvable, le système affiche une erreur."), ("Post-conditions", "Les détails de la demande sont affichés.")]),
    ("Consulter son historique d’approbation", [("Objectif", "Consulter les décisions prises sur une demande."), ("Acteur", "Simple Utilisateur, responsables"), ("Préconditions", "La demande a été soumise."), ("Scénario nominal", "L’utilisateur ouvre le tracker d’approbation. Le système affiche les approbateurs, leurs rôles, leurs décisions et les dates de décision."), ("Scénario alternatif", "Si aucune décision n’est encore prise, les étapes restent en attente."), ("Post-conditions", "L’historique d’approbation est affiché.")]),
    ("Traiter les demandes", [("Objectif", "Permettre aux responsables de traiter les demandes des employés."), ("Acteur", "Chef de Projet, Scrum Master, Gestionnaire des Talents, Gestionnaire des Ressources, Admin"), ("Préconditions", "Le responsable est authentifié et possède des demandes à traiter."), ("Scénario nominal", "Le responsable consulte les demandes, visualise les détails, puis approuve, refuse ou rouvre une demande selon son rôle."), ("Scénario alternatif", "Si le responsable n’est pas autorisé, l’action est refusée."), ("Post-conditions", "Le statut de la demande est mis à jour.")]),
    ("Traiter les demandes du TM", [("Objectif", "Traiter les demandes liées au Gestionnaire des Talents."), ("Acteur", "Gestionnaire des Ressources ou Admin"), ("Préconditions", "Une demande du TM est soumise."), ("Scénario nominal", "Le responsable autorisé consulte la demande du Talent Manager et prend une décision finale."), ("Scénario alternatif", "Si la demande ne respecte pas les règles RH, elle peut être refusée."), ("Post-conditions", "La demande du TM est approuvée ou refusée.")]),
    ("Traiter les demandes du RM", [("Objectif", "Traiter les demandes liées au Gestionnaire des Ressources."), ("Acteur", "Gestionnaire des Talents ou Admin"), ("Préconditions", "Une demande du RM est soumise."), ("Scénario nominal", "Le responsable autorisé consulte la demande du Resource Manager et valide ou refuse la demande."), ("Scénario alternatif", "Si la demande est incomplète ou invalide, elle est refusée ou rouverte."), ("Post-conditions", "La demande du RM change de statut selon la décision.")]),
]


body = [
    p("Chapitre 4 : Sprint 2 - Gestion des congés et du télétravail", style="Title", bold=True, size=32, align="center", color="2F75B5"),
    p("Introduction", style="Heading1"),
    p("Ce chapitre présente le deuxième sprint du projet Zum Portal, consacré à la gestion des congés et du télétravail. Ce sprint a pour objectif de permettre aux employés de créer, modifier, soumettre, annuler et suivre leurs demandes de congé ainsi que leurs plans de télétravail. Il permet également aux responsables de consulter les demandes des employés, de les valider, de les refuser ou de les rouvrir selon les règles métier définies dans l’application."),
    p("4.1 Planification du sprint 2", style="Heading1"),
    p("4.1.1 Objectif du Sprint 2", style="Heading2"),
    p("L’objectif principal de ce sprint est de développer deux modules RH importants : le module de gestion des congés et le module de gestion du télétravail."),
    p("Pour la gestion des congés, le système permet à l’employé de créer une demande sous forme de brouillon, de choisir le type de congé, de préciser la période, la durée, le motif si nécessaire, puis de soumettre la demande. Après soumission, la demande passe par une chaîne d’approbation impliquant les responsables concernés comme PM, SM, Talent Manager ou Resource Manager. Le système gère aussi le solde de congés, le solde de récupération, l’annulation, la réouverture et le suivi du statut."),
    p("Pour la gestion du télétravail, le système permet à l’employé de créer un plan de travail à distance, de sélectionner les dates concernées, de choisir le type de télétravail, Regular ou Emergency, et de soumettre la demande. Le système contrôle le solde disponible, les conflits avec les congés approuvés, les dates déjà réservées, les délais de soumission et le nombre maximal de jours consécutifs."),
    p("4.1.2 Backlog du Sprint 2", style="Heading2"),
    table(["ID", "User Story", "Tâches à réaliser", "Critères d’acceptation", "Priorité"], backlog),
    p("4.2 Analyse du diagramme de cas d’utilisation", style="Heading1"),
    p("4.2.1 Diagramme de cas d’utilisation global du Sprint 2", style="Heading2"),
    p("La figure suivante représente les acteurs et les cas d’utilisation du Sprint 2 relatifs à la gestion des congés et du télétravail.", italic=True),
    p("[Insérer ici le diagramme de cas d’utilisation global du Sprint 2]", align="center", italic=True, color="7F7F7F"),
    p("Figure : Diagramme de cas d’utilisation du Sprint 2", align="center", italic=True, color="2F75B5"),
    p("4.2.2 Description textuelle des cas d’utilisation du Sprint 2", style="Heading2"),
]

for name, rows in use_cases:
    body.append(p(f"Cas d’utilisation « {name} »", style="Heading3"))
    body.append(table(["Élément", "Description"], rows))

body += [
    p("4.2.3 Raffinement du cas d’utilisation « Gérer congés »", style="Heading2"),
    table(["Élément", "Description"], [
        ("Acteur principal", "Employé"),
        ("Acteurs secondaires", "PM, SM, Talent Manager, Resource Manager, Admin"),
        ("Objectif", "Permettre à un employé de créer, modifier, soumettre, annuler et suivre une demande de congé."),
        ("Préconditions", "L’utilisateur est authentifié et possède un solde ou une règle autorisant la demande."),
        ("Scénario nominal", "L’employé accède à l’interface des congés, crée une demande, choisit le type de congé, saisit les dates, ajoute les informations nécessaires, enregistre la demande en Draft puis la soumet. Le système vérifie les règles métier et crée la chaîne d’approbation. Les responsables traitent ensuite la demande."),
        ("Scénario alternatif", "Si les dates sont invalides, si le type exige une raison manquante, si la durée dépasse les limites ou si un conflit existe, le système affiche un message d’erreur."),
        ("Post-condition", "La demande est enregistrée avec un statut : Draft, Pending, Approved, Declined, Cancelled, Reopened ou Closed."),
    ]),
    p("4.2.4 Raffinement du cas d’utilisation « Gérer télétravail »", style="Heading2"),
    table(["Élément", "Description"], [
        ("Acteur principal", "Employé"),
        ("Acteurs secondaires", "Admin, Talent Manager, Resource Manager, PM, SM"),
        ("Objectif", "Permettre à l’employé de planifier et soumettre des jours de télétravail."),
        ("Préconditions", "L’utilisateur est authentifié et possède un solde WR disponible."),
        ("Scénario nominal", "L’employé accède à l’interface Work Remotely, sélectionne les dates, choisit Regular ou Emergency, ajoute une raison si nécessaire, sauvegarde le plan en Draft puis le soumet. Le système vérifie le solde, les conflits et les deadlines."),
        ("Scénario alternatif", "Si le solde est insuffisant, si une date chevauche un congé approuvé, si la deadline est dépassée ou si le nombre de jours consécutifs dépasse la limite, le système bloque la soumission."),
        ("Post-condition", "Le plan WR est enregistré avec un statut : Draft, Submitted, Rejected, Reopened, Canceled ou Closed."),
    ]),
    p("4.3 Conception", style="Heading1"),
    p("4.3.1 Diagrammes de séquence", style="Heading2"),
    p("4.3.1.1 Diagramme de séquence « Créer et soumettre une demande de congé »", style="Heading3"),
    p("Acteurs : Employé, Interface Angular, API Leave, Base de données."),
    p("Flux : saisie des informations, validation frontend, appel /leaves/create/, création Draft, puis appel /leaves/submit/<id>/, vérification notice period, solde et conflit WR, création des approbateurs, puis passage au statut Pending."),
    p("4.3.1.2 Diagramme de séquence « Approuver ou refuser une demande de congé »", style="Heading3"),
    p("Acteurs : Responsable, Interface Approvals, API LeaveApprover, Base de données."),
    p("Flux : consultation des demandes, choix Approved ou Declined, mise à jour de LeaveApprover, passage au prochain approbateur ou changement du statut final de la demande."),
    p("4.3.1.3 Diagramme de séquence « Créer et soumettre un plan de télétravail »", style="Heading3"),
    p("Acteurs : Employé, Interface Remote Work, API TT, Base de données."),
    p("Flux : sélection des dates, calcul du nombre de jours, sauvegarde Draft via /tt/create/, soumission via /tt/edit/<id>, vérification du solde WR, des conflits avec congés et des deadlines, puis passage au statut Submitted."),
    p("4.3.2 Diagramme de classe", style="Heading2"),
]

for item in [
    "User : employé connecté, possède leave_balance, recovery_balance, ttamount.",
    "LeaveType : définit les règles de congé : nom, minDays, maxDays, approbateurs, noticePeriod, deadlineTime.",
    "Leave : demande de congé avec leave_id, leave_start, leave_end, number_of_days, status, reason, custom_duration.",
    "LeaveApprover : approbateur d’une demande, avec rôle, ordre, décision et date de décision.",
    "TT : plan de télétravail avec tt_start, tt_end, remote_type, day_type, number_of_days, status.",
    "WorkRemoteSettings : paramètres globaux du télétravail : jours par semaine, rollover, deadline, max jours consécutifs.",
    "WRBalanceSnapshot : solde WR calculé et sauvegardé pour chaque utilisateur.",
]:
    body.append(bullet(item))

body += [
    p("4.4 Réalisation", style="Heading1"),
    p("Les figures suivantes représentent les interfaces développées dans le cadre de ce sprint :"),
]
for item in [
    "Interface « My Leaves » : liste des demandes de congé de l’employé.",
    "Modal de création/modification d’une demande de congé.",
    "Liste des demandes avec statuts Draft, Pending, Approved, Declined, Cancelled.",
    "Interface « Leaves Approvals » pour les responsables.",
    "Status Tracker d’une demande de congé.",
    "Interface « Remote Work » pour créer un plan de télétravail.",
    "Sélection des dates WR dans le calendrier.",
    "Interface admin/manager des plans WR.",
    "Interface « Leave Settings » contenant aussi les paramètres Working Remote.",
]:
    body.append(bullet(item))

body += [
    p("4.5 Test et validation", style="Heading1"),
    p("Les tests réalisés durant ce sprint sont les suivants :"),
]
for item in [
    "Création d’une demande de congé avec dates valides.",
    "Vérification du calcul automatique des jours ouvrables.",
    "Soumission d’une demande Draft vers Pending.",
    "Approbation/refus par un responsable.",
    "Annulation d’un congé approuvé avant la deadline.",
    "Blocage d’un congé Emergency sans raison.",
    "Création d’un plan télétravail Regular.",
    "Création d’un plan télétravail Emergency avec raison obligatoire.",
    "Blocage d’un WR en cas de solde insuffisant.",
    "Blocage d’un WR chevauchant un congé approuvé.",
    "Vérification des filtres, pagination et recherche dans les tableaux.",
]:
    body.append(bullet(item))

body += [
    p("Conclusion", style="Heading1"),
    p("Au cours de ce sprint, nous avons réalisé deux modules essentiels pour la gestion RH de Zum Portal : la gestion des congés et la gestion du télétravail. Le module des congés permet de gérer tout le cycle de vie d’une demande, depuis sa création jusqu’à son approbation, son annulation ou sa réouverture. Le module de télétravail permet de planifier les jours de travail à distance en respectant les règles de solde, de deadline et de conflit avec les congés. Ce sprint a permis d’améliorer l’automatisation des processus RH et d’offrir aux employés ainsi qu’aux responsables une interface claire pour le suivi et la validation des demandes."),
]

document_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{NS_W}">
  <w:body>
    {''.join(body)}
    <w:sectPr>
      <w:pgSz w:w="11906" w:h="16838"/>
      <w:pgMar w:top="1134" w:right="851" w:bottom="1134" w:left="851" w:header="708" w:footer="708" w:gutter="0"/>
    </w:sectPr>
  </w:body>
</w:document>'''

styles_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{NS_W}">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/><w:sz w:val="24"/></w:rPr><w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/><w:jc w:val="both"/></w:pPr></w:style>
  <w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:qFormat/><w:rPr><w:b/><w:sz w:val="32"/><w:color w:val="2F75B5"/></w:rPr><w:pPr><w:jc w:val="center"/><w:spacing w:after="240"/></w:pPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:qFormat/><w:rPr><w:b/><w:sz w:val="28"/><w:color w:val="1F4E79"/></w:rPr><w:pPr><w:spacing w:before="240" w:after="120"/></w:pPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:qFormat/><w:rPr><w:b/><w:sz w:val="26"/><w:color w:val="2F75B5"/></w:rPr><w:pPr><w:spacing w:before="200" w:after="100"/></w:pPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:qFormat/><w:rPr><w:b/><w:sz w:val="24"/><w:color w:val="404040"/></w:rPr><w:pPr><w:spacing w:before="160" w:after="80"/></w:pPr></w:style>
  <w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:tblPr><w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="9EADCC"/><w:left w:val="single" w:sz="4" w:space="0" w:color="9EADCC"/><w:bottom w:val="single" w:sz="4" w:space="0" w:color="9EADCC"/><w:right w:val="single" w:sz="4" w:space="0" w:color="9EADCC"/><w:insideH w:val="single" w:sz="4" w:space="0" w:color="9EADCC"/><w:insideV w:val="single" w:sz="4" w:space="0" w:color="9EADCC"/></w:tblBorders></w:tblPr></w:style>
</w:styles>'''

content_types = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>
</Types>'''

rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>'''

doc_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>
</Relationships>'''

settings = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:settings xmlns:w="{NS_W}"><w:zoom w:percent="100"/></w:settings>'''

with ZipFile(OUT, "w", ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml", content_types)
    z.writestr("_rels/.rels", rels)
    z.writestr("word/_rels/document.xml.rels", doc_rels)
    z.writestr("word/document.xml", document_xml)
    z.writestr("word/styles.xml", styles_xml)
    z.writestr("word/settings.xml", settings)

print(OUT.resolve())
