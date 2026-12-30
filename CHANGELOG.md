# Wijzigingen

## 1.19.0
- Kleurthema: keuze tussen Glas en Effen. Effen gebruikt dezelfde themakleuren, zonder kleurvlakken, doorschijnen en vervaging. De keuze geldt per apparaat.

## 1.18.2
- Kleurthema's in licht zijn zachter: Staal, Grafiet, Marine, Bos en Koper hebben een veel lichtere achtergrond.

## 1.18.1
- De zijbalk is iets breder (220 in plaats van 196 pixels), gelijk aan Gate, Shield en Files.

## 1.18.0
- Kleurthema's bij Instellingen: Standaard, Staal, Grafiet, Marine, Bos en Koper, elk in licht en donker. De keuze geldt per apparaat.

## 1.17.0
- Valt de verbinding met de server weg, dan staat bovenaan "Geen verbinding met de server", met de tijd van de laatste gegevens. De melding verdwijnt vanzelf en de pagina ververst dan weer.
- Na een herstart van de server laadt de pagina ook vanzelf opnieuw als je glassOS via een proxy opent.

## 1.16.3
Controleronde: betrouwbaarder als er iets misgaat, en restjes opgeruimd.
- Een cookie van een andere app op hetzelfde IP-adres kan je niet meer uit glassOS gooien.
- Is een instellingenbestand beschadigd, dan weigert glassOS het te wijzigen. Voorheen raakten de andere instellingen dan verloren.
- Een volle systeemschijf legt de bewaking en lopende taken niet meer stil.
- De bewaking doet elke taak apart: een fout bij de ene houdt meldingen en app-updates niet meer tegen.
- Een programma dat blijft hangen, wordt na vier uur gestopt en houdt andere taken niet voor altijd tegen.
- glassOS bijwerken wacht nu ook op kopiëren, schijven en systeemupdates, niet alleen op apps.
- Mislukt het bijwerken van glassOS, dan staat de reden in het logboek.
- Terugdraaien naar de vorige versie werkt ook zonder internet.
- Keurt Samba een share af, dan komen de vorige instellingen terug.
- Duurt de controle van een schijf te lang, dan heet die niet meer ten onrechte beschadigd.
- Een klik op een app-tegel gaat niet meer verloren als de pagina net ververst.
- De pagina Apps vraagt minder van de processor. Het menu van een app sluit ook met Escape en bij scrollen.

## 1.16.2
- Knoppen met een icoon links: een plusje bij Nieuwe app en het update-icoon bij Bijwerken, Alles bijwerken en Systeem bijwerken.

## 1.16.1
- Apps: de melding dat een app een map buiten de appdata gebruikt, verdwijnt direct na Eigenaar aanpassen. Voorheen bleef hij staan tot de app opnieuw startte.
- Ververst de pagina Apps tijdens het verslepen van een app, dan staat die niet meer even dubbel.
- Lukt het aanpassen niet, bijvoorbeeld op een schijf met exFAT of NTFS, dan staat er nu waarom.

## 1.16.0
Updates zijn gesplitst: apps op de pagina Apps, glassOS en het systeem op de pagina Updates.
- Een beschikbare app-update staat als regel boven de apps, met de versies en de knop Bijwerken. Zonder updates staat er niets. Het blauwe bolletje op de tegel is weg.
- App-updates verschijnen zodra de registry antwoordt. Voorheen wachtten ze op de lijst met systeemupdates van Debian, en dat was de oorzaak van de vertraging na Zoeken.
- glassOS zoekt ook bij het openen van de pagina Apps, hooguit eens per tien minuten. De knop Updates zoeken zoekt altijd.
- Is een app niet te controleren, dan meldt Updates zoeken welke en waarom.

## 1.15.7
Het bijwerken van apps is opgeschoond en betrouwbaarder.
- Een storing bij Docker of het netwerk telt niet meer als "actueel". Een bekende update blijft staan en op de pagina Updates staat welke app niet te controleren is en waarom.
- Alles bijwerken doet de apps na elkaar in plaats van tegelijk. Mislukt er een, dan gaat de rest door.
- Een app die uit staat, blijft uit na het bijwerken.
- Een mislukte automatische update wordt voor dezelfde versie hooguit eens per dag opnieuw geprobeerd.
- Alleen starten van een app wist een bekende update niet meer.
- Zoeken downloadt nooit meer iets. Ook een app waarvan Docker het oude image al vergeten is, wordt goed vergeleken.
- glassOS werkt zichzelf niet bij zolang er nog een app bezig is.

## 1.15.6
- Updates voor apps verschijnen veel sneller na Zoeken. Elke app wordt eerst alleen vergeleken; een app die daarvoor opgehaald moet worden, houdt de andere niet meer op.
- glassOS zoekt nu elk uur zelf naar app-updates in plaats van elke 12 uur.
- Zoeken controleert de apps ook als er nog een systeemupdate loopt.

## 1.15.5
- Bijwerken gaat alleen nog via de pagina Updates. De knoppen daarvoor zijn weg bij Apps.
- Apps: een beschikbare update is een klein blauw bolletje op de tegel, alleen als seintje.
- De balk over een nieuwe versie van glassOS opent de pagina Updates.

## 1.15.4
- Menu: iets grotere tekst en iconen, met iets meer ruimte tussen de items.

## 1.15.3
- Het logo staat op gelijke hoogte met de titel van de pagina.

## 1.15.2
- Dashboard: een logo met een doorzichtige achtergrond krijgt geen grijs vlak meer achter zich.

## 1.15.1
- Dashboard: alleen vastgezette apps staan er nog, als vierkante tegels. Zonder vastgezette apps kwamen eerst alle apps terug.

## 1.15.0
- Dashboard: apps zijn vast te zetten via de drie puntjes bij een app, met "Op dashboard tonen". Is er niets vastgezet, dan staan alle apps er.
- Dashboard: nieuw blok Aandacht met problemen, app-updates en systeemupdates. Is er niets, dan staat er "Alles in orde".
- Dashboard: een klik op processor, geheugen, download of upload opent de grafieken in de Monitor.

## 1.14.0
Grote controle van alle onderdelen.

Opgelost
- Apps: het statusbolletje was een breed balkje geworden.
- Bestanden: na een mislukte taak verdween de selectie steeds. Een half gekopieerd bestand blijft niet meer achter.
- Instellingen: een fout huidig wachtwoord geeft nu een melding in plaats van de pagina opnieuw te laden.
- Updates: de keuze bij Terugdraaien sprong na een paar seconden terug.
- Images opruimen: antwoordt Docker niet, dan wordt er niets verwijderd.
- Rechten: een bestand dat een draaiende app intussen weghaalt, geeft geen onterechte melding meer.
- Terminal: past in zijn vak en de verbinding sluit als de pagina wisselt.

Lichter
- Pagina's laden sneller: de browser bewaart de interface en de logo's, en de terminal wordt pas geladen als die nodig is.
- Processen worden alleen gelezen zolang Taakbeheer open is.
- Containers worden rechtstreeks bij Docker opgevraagd, zonder los programma per keer.

Weergave
- Logboek, shares en vensters passen op een telefoon. Een iPhone zoomt niet meer in bij het invullen van een veld.
- Gelijke tussenruimtes, dezelfde terugknop overal en gelijke vakken bij een container.

## 1.13.0
- Taakbeheer staat op een eigen pagina, te openen met de knop op de Monitor. Alle processen staan erin, ook die van het systeem en van containers, zodat een grootverbruiker altijd zichtbaar is.
- Telefoon: namen in lijsten worden niet meer groter weergegeven als de telefoon gedraaid is.

## 1.12.0
Controleronde over Docker, schijven en de Monitor.
- Monitor: netwerk, lezen en schrijven per container worden nu exact gemeten. Kleine snelheden stonden eerst op 0, omdat Docker die tellers afgerond doorgaf.
- Monitor: de meting van containers is veel lichter en belast de server niet meer met losse programma's.
- Netwerksnelheden staan overal in bits per seconde (kbit/s, Mbit/s). Schijfsnelheden blijven in bytes.
- Dashboard: gebruikt dezelfde metingen als de Monitor. De grafieken zijn daardoor meteen gevuld.
- Waarschuwing als Docker niet antwoordt en als een container niet kon starten. Een container die steeds herstart staat er niet meer dubbel.
- Updates: het versienummer van een nieuwe image wordt nu ook gevonden bij registries die doorverwijzen naar hun opslag.
- Schijf afkoppelen: lukt het stoppen van een app niet, dan gaan de al gestopte apps weer aan.
- Apps wachten op hun schijf: mislukt de start, dan volgt een nieuwe poging.
- Updates: de regel "Zoeken naar systeemupdates: klaar" blijft niet meer staan. De pagina is ook lichter voor de server.
- Een tabblad op de achtergrond ververst niet meer.

## 1.11.2
- Monitor: alle tegels zijn even groot, drie per rij. De gegevens van de server staan in een smalle strook erboven.
- Monitor: de belasting per kern staat naast het totaal in de tegel Processor.
- Monitor: het zoekveld bij Processen past weer op een telefoon.

## 1.11.1
- Monitor: de processen van het systeem staan achter een knop, zodat de lijst alleen laat zien wat van gebruikers is.
- Monitor: een tegel Systeem met besturingssysteem, kernel, processor, geheugen, moederbord en BIOS (als de server die gegevens deelt). De infoknop is daardoor vervallen.
- Monitor: de tegel Temperaturen toont per soort sensor de hoogste waarde.

## 1.11.0
- Nieuwe pagina Monitor, in plaats van Taakbeheer: live cijfers van de processor (ook per kern), het geheugen, het netwerk, de schijfsnelheid, de temperaturen en de GPU (AMD en NVIDIA), met per tegel een eigen pagina met grafieken over 5 minuten, 1 uur en 24 uur.
- Per container: processor, geheugen, netwerk, lezen en schrijven, met status (gezond, gestopt, herstart steeds) en een eigen pagina met grafieken.
- Statusregel bovenaan met wat aandacht vraagt, systeeminformatie achter de infoknop en een lijst met processen die je kunt zoeken, sorteren en beëindigen.
- De metingen draaien op de achtergrond en lezen alleen mee. Schijven worden niet via SMART uitgelezen, dus een slapende schijf blijft slapen.

## 1.10.1
- Zoeken naar app-updates is veel sneller: glassOS vraagt bij de registry alleen het versienummer (digest) van de nieuwste image op en vergelijkt dat met wat er draait, zoals Dock. Er wordt niets meer opgehaald om te controleren. Kan vergelijken niet (privé-image, lokaal gebouwd), dan haalt glassOS de image voor die app op, zoals voorheen.

## 1.10.0
- Instellingen, Back-up: knop "Alle composes (zip)" downloadt de compose-bestanden van alle apps (ook gestopte) in één zip, één bestand per app.

## 1.9.4
- Controleronde. Een gedownload glassOS-pakket wordt nu ook op grootte gecontroleerd, zodat een afgebroken download nooit wordt geïnstalleerd.
- Eén app die niet te controleren is, breekt het zoeken naar updates van de andere apps niet meer af.
- Foutmeldingen bewaren hun oorzaak netjes in de code. Geen zichtbare wijzigingen.

## 1.9.3
- Mobiele weergave: op de schijfpagina staan de knoppen van een partitie onder de tekst in plaats van erdoorheen, en op Instellingen hebben vakken geen lege ruimte meer.

## 1.9.2
- Zoeken naar app-updates controleert vier apps tegelijk in plaats van één voor één, zodat updates veel eerder verschijnen.

## 1.9.1
- De zijbalk is terug. De indeling met tabbladen bovenin (1.9.0) is ingetrokken.

## 1.9.0
- Indeling met tabbladen bovenin in plaats van een zijbalk. Ingetrokken in 1.9.1.

## 1.8.7
- Verouderde toelichting in de code over de automatische back-up verwijderd. Geen zichtbare wijzigingen.

## 1.8.6
- Opschoning: ongebruikte variabelen en een ongebruikt veld weggehaald, architectuurbeschrijving bijgewerkt. Geen zichtbare wijzigingen.

## 1.8.5
- Gebruikers: accounts van programma's (zoals wsdd2 en libvirt-qemu) staan niet meer in de lijst. Alleen echte gebruikers worden getoond.

## 1.8.4
- Images opruimen: een image met een naam maar zonder tag (zoals homebridge/homebridge:<none>) werd door Docker geweigerd. Zulke images worden nu op id verwijderd.

## 1.8.3
- Updates: bij Alles bijwerken zie je nu per app "Bezig met bijwerken…", en een mislukte update wordt gemeld. De knop blijft uitgeschakeld zolang er een app wordt bijgewerkt.

## 1.8.2
- Ongebruikte Docker-images opruimen staat nu onder Instellingen, niet meer op de pagina Updates.

## 1.8.1
- Images opruimen: de lijst toonde ook tussenlagen van andere images, die Docker niet los wil verwijderen, waardoor opruimen niets leek te doen. Nu alleen echt losse images; weigert Docker er toch een, dan staat de reden in de melding en in het logboek.

## 1.8.0
- Schijven laten slapen: bij een draaiende schijf kies je Uit of na 5 minuten tot 1 uur stilstand (hdparm, met knop om het te installeren). glassOS maakt een slapende schijf niet wakker. Niet voor systeemschijven, USB-schijven en SSD's.
- Meldingen in de browser bij echte problemen, per apparaat aan of uit (Instellingen). Een probleem moet 5 minuten aanhouden, meldingen worden gebundeld, hooguit één per kwartier, hetzelfde probleem hooguit elke 6 uur, en tussen 23:00 en 07:00 blijft het stil. Werkt alleen via een https-adres.
- Automatische veiligheidsupdates (Instellingen), standaard uit.
- Shares: meerdere mappen tegelijk delen is veel sneller (Samba wordt één keer gecontroleerd en herstart, niet per map).
- Shares: de appdata delen kan nu met één klik (Appdata delen). De eigenaar van de appdata blijft ongemoeid; schrijvers werken als root, zodat de apps blijven werken.
- Knoppen met een trage actie tonen Bezig… en zijn dan uitgeschakeld.
- Foutmeldingen in een venster zijn weer zichtbaar (ze verdwenen achter het venster).
- Updates: ongebruikte Docker-images zien en opruimen. Images van geïnstalleerde apps blijven staan.

## 1.7.1
- Automatische nachtelijke back-up en terugzetten vanaf een schijf zijn weer weg: niet veilig genoeg. Back-up maak en zet je terug met een bestand, handmatig.

## 1.7.0
- Shares: meerdere mappen tegelijk delen. Bij Nieuwe share kies je Meerdere mappen tegelijk, vinkt de mappen aan en stelt één keer de rechten in; elke map wordt een eigen share met de mapnaam.
- Apps: de compose van een app downloaden, via het menu van de tegel en op de app-pagina.
- Apps: een yaml-bestand in het compose-veld slepen werkt als plakken.
- Back-up is nu volledig, zonder appdata: ook gebruikers (met wachtwoordhash, zelfde gebruikersnummer als dat vrij is), servernaam, tijdzone en de appdata-plek. Het bestand bevat wachtwoordhashes en wachtwoorden uit compose-bestanden; bewaar het veilig. Het Samba-wachtwoord van een share moet je na terugzetten opnieuw instellen.
- Back-up: automatisch elke nacht naar een gekozen schijf (Instellingen), de laatste 7 blijven bewaard. Er wordt nooit op de systeemschijf geschreven als die schijf er niet is.
- Terugzetten: kies een back-up die op een aangekoppelde schijf staat, ook op het startscherm van een nieuwe installatie, of een bestand van je computer. Bestaande apps, shares en gebruikers blijven ongemoeid.

## 1.6.2
- Machines (virtuele machines) zijn er weer uit. Verder is alles gelijk aan 1.5.0.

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
