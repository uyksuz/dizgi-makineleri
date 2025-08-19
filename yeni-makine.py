# -*- coding: utf-8 -*-
import os
import sys
import shutil
import pymysql
from pymysql import Error
import re
try:
    import configparser
except ImportError:

    import ConfigParser as configparser
import socket
import logging
from datetime import datetime
import csv
import io 
import codecs

if getattr(sys, 'frozen', False):
    SCRIPT_DIR = os.path.dirname(sys.executable)
else:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

CONFIG_FILE = os.path.join(SCRIPT_DIR, 'mconfig.ini') 
ERROR_LOG_FILE = os.path.join(SCRIPT_DIR, 'merror_b.log')

logging.basicConfig(
    filename=ERROR_LOG_FILE,
    level=logging.ERROR, 
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

def get_machine_id(config):
    """Makinenin ID'sini alır - config'den veya IP'den."""
    try:
        try:
            machine_id_setting = config.get('MACHINE', 'machine_id')
        except:
            machine_id_setting = 'auto'
            
        if machine_id_setting.lower() == 'auto':
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(("8.8.8.8", 80))
                ip = s.getsockname()[0]
            finally:
                s.close()
            return ip
        else:
            return machine_id_setting
    except Exception as e:
        logging.error("Machine ID alınırken hata: {0}".format(e))
        return "unknown"

def load_config():
    """Config dosyasını yükler."""
    config = configparser.ConfigParser()
    try:
        if not os.path.exists(CONFIG_FILE):
            raise IOError("Config dosyası bulunamadı: {0}".format(CONFIG_FILE))
        
        config.read(CONFIG_FILE)
        return config
    except Exception as e:
        logging.error("Config dosyası yüklenirken hata: {0}".format(e))
        raise

try:
    config = load_config()
    
    DB_CONFIG = {
        'host': config.get('DATABASE', 'host'),
        'user': config.get('DATABASE', 'user'),
        'password': config.get('DATABASE', 'password'),
        'database': config.get('DATABASE', 'database'),
        'port': config.getint('DATABASE', 'port')
    }
    
    LOG_KLASORU = SCRIPT_DIR
    HEDEF_KLASOR = os.path.join(LOG_KLASORU, config.get('PATHS', 'old_folder'))
    try:
        HARIC_TUTULACAK_DOSYA = config.get('PATHS', 'excluded_file')
    except:
        HARIC_TUTULACAK_DOSYA = ""
    
    MACHINE_ID = get_machine_id(config)
    
except Exception as e:
    logging.error("Başlangıç ayarları yüklenirken kritik hata: {0}".format(e))
    print("Başlangıç ayarları yüklenirken kritik hata: {0}".format(e))
    sys.exit(1)


def connect_db():
    """MySQL veritabanına bağlanır."""
    try:
        conn = pymysql.connect(
            host=DB_CONFIG['host'],
            user=DB_CONFIG['user'],
            password=DB_CONFIG['password'],
            database=DB_CONFIG['database'],
            port=DB_CONFIG['port'],
            charset='utf8mb4'
        )
        print("Veritabanı bağlantısı başarılı!")
        return conn
    except Error as e:
        logging.error("MySQL bağlantı hatası: {0}".format(e))
        print("Veritabanı bağlantı hatası: {0}".format(e))
        return None
    except Exception as e:
        logging.error("Beklenmeyen veritabanı hatası: {0}".format(e))
        print("Beklenmeyen veritabanı hatası: {0}".format(e))
        return None


def safe_int(value):
    """Güvenli int çevrimi. Sayısal değerler için kullanılır."""
    try:
        return int(float(value or 0))
    except (ValueError, TypeError):
        return 0


def parse_csv_section(section_content):
    """Başlıkları olan bir CSV bölümünü sözlük listesine ayrıştırır."""
    reader = None
    try:
        reader = csv.reader(io.StringIO(section_content.strip()))
    except TypeError:
        try:
            reader = csv.reader(io.StringIO(unicode(section_content.strip())))
        except NameError:
             pass
        except Exception as e:
             logging.warning("CSV section could not be read with StringIO (Unicode attempt): {0}".format(e))
    
    if reader is None:
        return []

    try:
        headers = next(reader)
     
        headers = [h.strip() for h in headers]
    except StopIteration:
  
        return []
    except Exception as e:
        logging.warning("Error reading CSV headers: {0}".format(e))
        return []

    data = []
    for row in reader:
        
        if not row or all(v.strip() == '' for v in row):
            continue
        
    
        row_data = dict(zip(headers, [v.strip() for v in row]))
        data.append(row_data)
    return data

def parse_log_data(filepath, content):
    """Log dosyasını ayrıştırır ve standart veri yapısına dönüştürür."""
    filename = os.path.basename(filepath)
    log_title = os.path.splitext(filename)[0]

 
    sections_raw = re.split(r'(\[[\w\s]+\])', content)
    data_sections = {}
    
    for i in range(1, len(sections_raw), 2):
        if i+1 < len(sections_raw):
            section_name = sections_raw[i].strip('[]')
            section_content = sections_raw[i+1].strip()
            data_sections[section_name] = section_content

  
    rapor_zamani = None
    if 'Last Update' in data_sections:
        try:
        
            rapor_zamani = datetime.strptime(data_sections['Last Update'], '%Y/%m/%d %H:%M:%S')
        except ValueError:
            logging.warning("[Last Update] zamanı ayrıştırılamadı. Dosya zamanı kullanılıyor.")
            
    if rapor_zamani is None:
   
        rapor_zamani = datetime.fromtimestamp(os.path.getctime(filepath))


    main_stats = {}
    if 'Tact' in data_sections:
       
        tact_data = parse_csv_section(data_sections['Tact'])
        if tact_data:
            tact_stats = tact_data[0]
       
            main_stats = {
                'panel_count': tact_stats.get('Completed Board Num'),
                'pcb_count': tact_stats.get('Completed Block Num'),
                'mean_time_per_pcb': tact_stats.get('Table A Mount Cycle Time'),
                'transfer_time_per_pcb': tact_stats.get('Transfer Cycle Time'),
                'wait_time': tact_stats.get('Wait Time'),
                'panel_in_count': tact_stats.get('Conveyor In'),
                'panel_out_count': tact_stats.get('Conveyor Out'),
                'placement_rate': tact_stats.get('Mount Rate'),
                'place_count': tact_stats.get('Total Parts Consumption'),
            }

   
    feeder_stats = []
    if 'Parts' in data_sections:
        parts_data = parse_csv_section(data_sections['Parts'])
        for part in parts_data:
            consumption = part.get('Total Parts Consumption')
           
            if not part.get('Part Name') or safe_int(consumption) == 0:
                continue

            pickup_error = part.get('Total PickUp Error')
            vision_error = part.get('Total Vision Error')
            nozzle_error = part.get('Total Nozzle Error') 
            
            
            discarded = safe_int(vision_error) + safe_int(nozzle_error)
      
            total_pickups = safe_int(consumption) + discarded

            # Feeder Type değerini enum değerine dönüştür
            feeder_type = part.get('Feeder Type', '')
            if 'Tape' in feeder_type:
                besleyici_tipi = 'Tape'
            elif 'Stick' in feeder_type:
                besleyici_tipi = 'Stick'
            elif 'Tray' in feeder_type:
                besleyici_tipi = 'Tray'
            else:
                besleyici_tipi = 'Tape'  # Varsayılan değer

            feeder_stats.append({
                'besleyici_tipi': besleyici_tipi,
                'besleyici_yuvasi': part.get('Set No.'),
                'komponent_kodu': part.get('P.No.'), 
                'komponent_adi': part.get('Part Name'),
                'toplam_alma': total_pickups,
                'alma_hatasi': pickup_error,
                'yerlestirme_sayisi': consumption,
                'yerlestirme_hatasi': nozzle_error,
                'tanima_hatasi': vision_error,
                'atilan_parca': discarded
            })

  
    head_stats = []
    nozzle_stats = []
    if 'Head' in data_sections:
        head_data = parse_csv_section(data_sections['Head'])
        
  
        nozzle_pattern = re.compile(r'^([0-9A-Z]{2})Nozzle ')

        for head in head_data:
            consumption = head.get('Total Parts Consumption')
         
            if safe_int(consumption) == 0:
                continue

            pickup_error = head.get('Total PickUp Error')
            vision_error = head.get('Total Vision Error')
            nozzle_error = head.get('Total Nozzle Error')
            
         
            discarded = safe_int(vision_error) + safe_int(nozzle_error)
            total_pickups = safe_int(consumption) + discarded

            # Head No. değerinden sadece sayısal kısmı al (örn: "1A" -> 1)
            head_no = head.get('Head No.', '')
            kafa_numarasi = 0
            if head_no:
                # Alfanümerik değerden sayısal kısmı çıkar
                numeric_match = re.search(r'\d+', str(head_no))
                if numeric_match:
                    kafa_numarasi = int(numeric_match.group())
            
            head_stats.append({
                'kafa_numarasi': kafa_numarasi,
                'alinan_komponent': total_pickups,
                'alma_hatasi': pickup_error,
                'yerlestirilen_komponent': consumption,
                'yerlestirme_hatasi': nozzle_error,
                'tanima_hatasi': vision_error,
                'atilan_parca': discarded
            })

       
            nozzle_ids = set()
            for key in head.keys():
                match = nozzle_pattern.match(key)
                if match:
                    nozzle_ids.add(match.group(1))
            
         
            for nid in nozzle_ids:
             
                prefix = nid + 'Nozzle Total '
                n_consumption = head.get(prefix + "Parts Consumption")
                
             
                if safe_int(n_consumption) > 0:
                    n_pickup_error = head.get(prefix + "PickUp Error")
                    n_vision_error = head.get(prefix + "Vision Error")
                    n_nozzle_error = head.get(prefix + "Nozzle Error")

                 
                    n_discarded = safe_int(n_vision_error) + safe_int(n_nozzle_error)
                    n_total_pickups = safe_int(n_consumption) + n_discarded

                    nozzle_stats.append({
                        'nozul_numarasi': nid,
                        'nozul_tipi': None, 
                        'alinan_komponent': n_total_pickups,
                        'alma_hatasi': n_pickup_error,
                        'yerlestirilen_komponent': n_consumption,
                        'yerlestirme_hatasi': n_nozzle_error,
                        'tanima_hatasi': n_vision_error,
                        'atilan_parca': n_discarded
                    })


    return {
        'log_title': log_title,
        'rapor_zamani': rapor_zamani,
        'main_stats': main_stats,
        'head_stats': head_stats,
        'feeder_stats': feeder_stats,
        'nozzle_stats': nozzle_stats
    }




def process_log_file(filepath, conn):
    """Tek bir log dosyasını işler ve veritabanına kaydeder."""
    filename = os.path.basename(filepath)
    

    try:
        content = None
      
        encodings = ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1', 'shift_jis']
        
        for encoding in encodings:
            try:
          
                with codecs.open(filepath, 'r', encoding=encoding) as f:
                    content = f.read()
                break
            except UnicodeDecodeError:
                continue
            except Exception as e:
                logging.warning("Dosya okunurken hata ({0}): {1}".format(encoding, e))
                continue
        
        if content is None:
            raise Exception("Dosya hiçbir encoding ile okunamadı")

    except Exception as e:
        logging.error("{0} dosyası okunurken hata oluştu: {1}".format(filename, e))
        return False


    try:
       
        if '[Tact]' not in content or '[Version]' not in content:
             logging.error("Log dosyası beklenen format yapısında değil ([Tact] veya [Version] eksik): {0}".format(filename))
             return False

        parsed_data = parse_log_data(filepath, content)

    except Exception as e:
        logging.error("{0} dosyası ayrıştırılırken hata oluştu: {1}".format(filename, e))
        return False

   
    cursor = conn.cursor()
    try:
 
        try:
          
            conn.begin() 
        except:
         
             cursor.execute("START TRANSACTION;")

        
        print("Veritabanına kayıt yapılıyor: {0}".format(filename))
        # logging.info("Veritabanına kayıt başlatıldı: {0}".format(filename))  # Başarılı durumlar için log yazılmıyor

  
        main_stats = parsed_data['main_stats']
      
        cursor.execute("SHOW COLUMNS FROM uretim_raporu LIKE 'machine_id'")
        machine_id_exists = cursor.fetchone() is not None
        cursor.execute("SHOW COLUMNS FROM uretim_raporu LIKE 'rapor_zamani'")
        rapor_zamani_exists = cursor.fetchone() is not None

      
        uretim_columns = [
            'power_time', 'place_time', 'wait_time', 'run_time', 'stop_time', 'idle_time',
            'in_wait_time', 'out_wait_time', 'trans_time', 'wrong_stop_time', 'error_stop_time',
            'wrong_stop_count', 'error_stop_count', 'panel_in_count', 'panel_out_count',
            'panel_count', 'pcb_count', 'error_pcb_count', 'skip_pcb_count', 'operation_rate',
            'placement_rate', 'mean_time_per_pcb', 'real_time_per_pcb', 
            'transfer_time_per_pcb', 'place_count'
        ]
        
     
        insert_columns = ['log_title']
        insert_values = [parsed_data['log_title']]
        value_placeholders = ['%s']

        if machine_id_exists:
            insert_columns.append('machine_id')
            insert_values.append(MACHINE_ID)
            value_placeholders.append('%s')
        
        if rapor_zamani_exists:
            insert_columns.append('rapor_zamani')
            insert_values.append(parsed_data['rapor_zamani'])
            value_placeholders.append('%s')

        for col in uretim_columns:
            insert_columns.append(col)
     
            insert_values.append(main_stats.get(col)) 
            value_placeholders.append('%s')

        sql_uretim = "INSERT INTO uretim_raporu ({0}) VALUES ({1});".format(
            ', '.join(insert_columns),
            ', '.join(value_placeholders)
        )

        cursor.execute(sql_uretim, tuple(insert_values))
        rapor_id = cursor.lastrowid
        print("Ana rapor kaydedildi, ID: {0}".format(rapor_id))

 
        if parsed_data['head_stats']:
            sql_kafa = """
                INSERT INTO kafa_istatistikleri (rapor_id, kafa_numarasi, alinan_komponent, alma_hatasi, yerlestirilen_komponent, yerlestirme_hatasi, tanima_hatasi, atilan_parca)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
            """
            kafa_values = []
            for stat in parsed_data['head_stats']:
                kafa_values.append((
                    rapor_id, stat['kafa_numarasi'], stat['alinan_komponent'], stat['alma_hatasi'],
                    stat['yerlestirilen_komponent'], stat['yerlestirme_hatasi'], stat['tanima_hatasi'], stat['atilan_parca']
                ))
         
            cursor.executemany(sql_kafa, kafa_values)
            print("Kafa istatistikleri kaydedildi: {0} kayıt".format(len(kafa_values)))

       
        if parsed_data['feeder_stats']:
            sql_besleyici = """
                INSERT INTO besleyici_istatistikleri (rapor_id, besleyici_tipi, besleyici_yuvasi, komponent_kodu, komponent_adi, toplam_alma, alma_hatasi, yerlestirme_sayisi, yerlestirme_hatasi, tanima_hatasi, atilan_parca)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """
            besleyici_values = []
            for stat in parsed_data['feeder_stats']:
                 besleyici_values.append((
                    rapor_id, stat['besleyici_tipi'], stat['besleyici_yuvasi'], stat['komponent_kodu'], stat['komponent_adi'],
                    stat['toplam_alma'], stat['alma_hatasi'], stat['yerlestirme_sayisi'], stat['yerlestirme_hatasi'],
                    stat['tanima_hatasi'], stat['atilan_parca']
                ))
            cursor.executemany(sql_besleyici, besleyici_values)
            print("Besleyici istatistikleri kaydedildi: {0} kayıt".format(len(besleyici_values)))

   
        if parsed_data['nozzle_stats']:
            sql_nozul = """
                INSERT INTO nozul_istatistikleri (rapor_id, nozul_numarasi, nozul_tipi, alinan_komponent, alma_hatasi, yerlestirilen_komponent, yerlestirme_hatasi, tanima_hatasi, atilan_parca)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
            """
            nozul_values = []
            for stat in parsed_data['nozzle_stats']:
                nozul_values.append((
                    rapor_id, stat['nozul_numarasi'], stat['nozul_tipi'], stat['alinan_komponent'], stat['alma_hatasi'],
                    stat['yerlestirilen_komponent'], stat['yerlestirme_hatasi'], stat['tanima_hatasi'], stat['atilan_parca']
                ))
            cursor.executemany(sql_nozul, nozul_values)
            print("Nozul istatistikleri kaydedildi: {0} kayıt".format(len(nozul_values)))
            
        conn.commit()
        print("Veritabanı işlemi tamamlandı (COMMIT)")
        
    
        try:
         
            if not os.path.exists(HEDEF_KLASOR):
                 os.makedirs(HEDEF_KLASOR)
            shutil.move(filepath, os.path.join(HEDEF_KLASOR, filename))
        except Exception as e:
            logging.error("Dosya taşınırken hata: {0} -> {1}. Hata: {2}".format(filepath, HEDEF_KLASOR, e))

        
   
        success_msg = "Log dosyası başarıyla işlendi ve veritabanına kaydedildi: {0} (Machine: {1}, Time: {2})".format(
            filename, MACHINE_ID, parsed_data['rapor_zamani'].strftime('%Y-%m-%d %H:%M:%S')
        )
        # logging.info(success_msg)  # Başarılı durumlar için log yazılmıyor
        print(success_msg)
        
        return True

    except Exception as e:
        conn.rollback()
        print("Veritabanı hatası (ROLLBACK): {0}".format(e))
    
        import traceback
        tb = traceback.format_exc()
        logging.error("Veritabanına kayıt sırasında hata oluştu. İşlem geri alındı (ROLLBACK). Dosya: {0}, Hata: {1}\n{2}".format(filename, e, tb))
        return False
    finally:
        cursor.close()

def main():
    """Ana fonksiyon, tüm süreci yönetir."""
    try:
    
        if not os.path.exists(HEDEF_KLASOR):
            try:
                os.makedirs(HEDEF_KLASOR)
            except Exception as e:
                logging.error("Hedef klasör oluşturulamadı: {0}. Hata: {1}".format(HEDEF_KLASOR, e))
                sys.exit(1)

        conn = connect_db()
        if not conn:
          
            sys.exit(1)

        try:
            
            excluded_files = set([HARIC_TUTULACAK_DOSYA, os.path.basename(ERROR_LOG_FILE), os.path.basename(CONFIG_FILE)])
            
         
            files_to_process = []
            for f in os.listdir(LOG_KLASORU):
             
                if (f.lower().endswith(".log") or f.lower().endswith(".csv")) \
                    and f not in excluded_files \
                    and os.path.isfile(os.path.join(LOG_KLASORU, f)):
                    files_to_process.append(f)

            
            if not files_to_process:
                print("İşlenecek dosya bulunamadı.")
                # logging.info("İşlenecek dosya bulunamadı.")  # Başarılı durumlar için log yazılmıyor
                return

            print("Bulunan dosyalar: {0}".format(len(files_to_process)))
            processed_count = 0
            failed_count = 0
            for filename in files_to_process:
                filepath = os.path.join(LOG_KLASORU, filename)
                print("\n--- İşleniyor: {0} ---".format(filename))
                try:
                   
                    try:
                      
                        conn.ping(reconnect=True)
                    except:
                        logging.warning("MySQL bağlantısı koptu, yeniden bağlanılıyor...")
                        conn = connect_db()
                        if not conn:
                            logging.error("Yeniden bağlanılamadı. İşlem durduruluyor.")
                            break
                            
                    if process_log_file(filepath, conn):
                        processed_count += 1
                        print("✓ Başarılı")
                    else:
                        failed_count += 1
                   
                        print("✗ Başarısız (Detaylar için {0} dosyasını kontrol edin)".format(os.path.basename(ERROR_LOG_FILE)))
                except Exception as e:
              
                    failed_count += 1
                    logging.error("Dosya işlenirken beklenmedik kritik hata - {0}: {1}".format(filename, e))
                    print("✗ Kritik Hata: {0} - {1}".format(filename, e))
                    continue
            
            final_msg = "\nİşlem tamamlandı. Başarılı: {0}, Başarısız: {1}.".format(processed_count, failed_count)
            print(final_msg)
            # logging.info(final_msg)  # Başarılı durumlar için log yazılmıyor
                
        except Exception as e:
            logging.error("Dosya işleme sırasında genel bir hata oluştu: {0}".format(e))
            print("GENEL HATA: {0}".format(e))
        finally:
       
            try:
                if conn:
                    conn.close()
                    print("Veritabanı bağlantısı kapatıldı.")
                    # logging.info("Veritabanı bağlantısı kapatıldı.")  # Başarılı durumlar için log yazılmıyor
            except Exception as e:
                logging.warning("Veritabanı bağlantısı kapatılırken hata: {0}".format(e))
                    
    except Exception as e:
        logging.error("Ana fonksiyonda kritik hata: {0}".format(e))
        print("Ana fonksiyonda kritik hata: {0}".format(e))

if __name__ == "__main__":
    # logging.info("Program başlatıldı (Makine B Özel Sürüm)")  # Başarılı durumlar için log yazılmıyor
    main()
    # logging.info("Program sonlandırıldı")  # Başarılı durumlar için log yazılmıyor
