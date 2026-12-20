# Wijzigingen

## 1.6.1
- Machines: duidelijke melding als een andere dienst (zoals AdGuard of Pi-hole) poort 53 bezet houdt.
- Machines: de keuzes voor een nieuwe machine worden alleen opgehaald als dat venster open is; de pagina ververst lichter.
- Machines: ISO-lijst na uploaden of downloaden ververst op één plek.

## 1.6.0
- Nieuw: pagina Machines voor virtuele machines (KVM/QEMU via libvirt). Windows 11, Windows 10 en Linux, met een voorstel voor geheugen, kernen en schijf dat aan te passen is.
- Opslag per machine op een schijf naar keuze; ISO uploaden, kiezen uit een map of downloaden via een link.
- Het scherm van een machine opent in glassOS, achter dezelfde login, met volledig scherm en Ctrl+Alt+Del.
- Machines draaien achter NAT op het standaard netwerk van libvirt; het netwerk van de server verandert niet.
- Uitgeschakelde icoonknoppen zijn nu ook zichtbaar uitgeschakeld.

## 1.5.0
- Updates: elke app met logo, versie (oud en nieuw, als de maker die meegeeft) en een eigen knop Bijwerken.
- Knop Alles bijwerken op de pagina Apps en op de pagina Updates (bij twee of meer updates).
- Apps: het vierkant achter het logo op de tegel is weg.

## 1.4.3
- Apps: het potloodje op de tegel is vervallen; Bewerken staat nu bovenaan in het menu met de drie puntjes.

## 1.4.2
- Apps: een beschikbare update staat als klein rondje met update-icoon in de rechterbovenhoek van de tegel, in plaats van een stip op het logo.

## 1.4.1
- Icoon voor het beginscherm (iPhone en Android) en een manifest: vanaf het beginscherm opent glassOS als eigen venster.

## 1.4.0
- Bestanden: verwijderen, met bevestiging. Schijven, de mappen direct onder /mnt, /media, /srv en /home en de appdata-map blijven altijd staan; een map waarin een andere schijf is aangekoppeld wordt geweigerd.
- Controleronde: ongeldige verzoeklengte wordt geweigerd; een nieuwe gebruiker wordt pas aangemaakt als het wachtwoord klopt; een sharenaam van alleen spaties wordt geweigerd; app-gegevens worden niet meer door twee taken tegelijk overschreven; automatisch bijwerken en het starten van apps na het terugkomen van de appdata-schijf slaan niets meer over als er net een andere taak loopt.

## 1.3.3
- Shares zijn zichtbaar in het netwerk: Finder (Mac) en Verkenner (Windows) tonen de server zonder adres in te typen. Samba wordt daarvoor samen met avahi-daemon en wsdd2 geïnstalleerd. Bij een bestaande installatie staat op de pagina Shares een knop om dit aan te vullen.

## 1.3.2
- Shares: kortere, technische melding als er geen schrijftoegang is; "Eigenaar wijzigen naar schrijver (recursief)" staat dan standaard aan.

## 1.3.1
- Schijven: een aankoppelpunt van een schijf die even niet is aangesloten, wordt niet meer aan een andere schijf gegeven.
- Schijven: formatteren met een naam die al in gebruik is, geeft de nieuwe schijf een nummer erachter in plaats van na het wissen te stoppen.

## 1.3.0
- Mobiel: het menu zit achter een menuknop in plaats van een rij icoontjes, met de namen van de pagina's, de dag/nacht-schakelaar en Uitloggen.

## 1.2.0
- Apps: horizontale tegels zoals op de andere pagina's, met het logo links en de naam, status en het adres ernaast.
- Apps: volgorde wijzigen door een tegel te slepen (muis: klikken en slepen; iPhone/iPad: even vasthouden en slepen). De volgorde geldt op elk apparaat en ook op het dashboard.

## 1.1.1
- Apps: klikken op het logo of de naam van een tegel opent de app weer; voorheen werkte alleen een leeg deel van de tegel.

## 1.1.0
- Instellingen: back-up van apps (compose, naam, link, logo) en shares in één bestand, zonder appdata. Terugzetten slaat bestaande apps en shares over en start apps die aan stonden.
- Instellingen: server herstarten en afsluiten, elk met bevestiging. Na een herstart laadt de pagina vanzelf opnieuw.

## 1.0.6
- Apps: een beschikbare update is een stip op de hoek van het beeldmerk in plaats van tekst.

## 1.0.5
- Na een nieuw wachtwoord of het verwijderen van een account worden andere sessies van die gebruiker uitgelogd.

## 1.0.4
- Logo linksboven groter; "glass" in dunne letters, "OS" blijft dik.

## 1.0.3
- App-updates worden weer herkend. Na het ophalen van een nieuw image vergeleek glassOS het oude image met zichzelf.

## 1.0.2
- Apps: beeldmerk gecentreerd op de tegel.
- Apps: de knoppen op een tegel verschijnen bij aanwijzen met de muis.

## 1.0.1
- Instellingen: blokken even breed en hoog, knoppen op één lijn.
- Keuzelijsten zijn even hoog als invoervelden.

## 1.0.0
Eerste versie.

- Apps met een compose-maker: tekst en formulier zijn één bron.
- Appdata-rechten worden vanzelf goed gezet.
- Schijven bekijken, aankoppelen, afkoppelen, formatteren en SMART.
- Linux-gebruikers, SMB-shares, eenvoudige bestandenpagina.
- Taakbeheer, systeemupdates, zelf bijwerken en terugdraaien.
- Webterminal, logboek, waarschuwingen, licht en donker.
