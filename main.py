import pymongo, pathlib, os, xxhash
from pathlib import Path
from pymongo import MongoClient
from pymongo.server_api import ServerApi
from os.path import dirname
from functools import reduce

home = Path.home()

def fix_path(p):
    path = f'{home}p[1:]'
    return path.strip()

def mongo_client(username, password, host='localhost', port=27017):
    url = f'mongodb://{username}:{password}@{host}:{port}'
    return pymongo.MongoClient(url, server_api=ServerApi('1'))
    
def hash_file(path):
    with open(path, 'rb') as f:
        return xxhash.xxh64(f.read()).hexdigest()


class PDFCleaner:
    def __init__(self, path_file):
        home = pathlib.Path.home()
        fix_dir = lambda d: f'{home}{d.strip()[1:]}'
        with open(path_file) as f:
            self._paths = {fix_dir(l) for l in f.readlines()}
        self._mc = mongo_client('admin', 'password')
        self._ingestion_db = self._mc.get_database('ingestion')
        self.dedup = self._ingestion_db['dedup']
        self._preferred_prefixes = [
            '/home/samantha/private/host1'
        ]
        self._paths_to_remove = []

    def remove_paths(self):
        for p in self._paths_to_remove:
            self._drop_immediate(p)
        self._paths_to_remove = []
        

    def _drop_file(self, path):
        self._paths_to_remove.append(path)

    def _drop_immediate(path):
        self._paths.remove(path)
        Path(path).unlink(missing_ok=True)

    def find_duplicates(self):
        for path in self._paths:
            if '.Trash' in path:
                self._drop_file(path)
                continue
            if '/home/samantha/work' in path:
                self._drop_file(path)
                continue
            if '/home/samantha/.' in path:
                self._drop_file(path)
                continue
            hash  = hash_file(path)
            known = self.dedup.find_one({'_id': hash})
            if known:
                known['paths'].append(path)
                #print(known)
                self.dedup.update_one({'_id': hash}, {'$set': {'paths': known['paths']}})
            else:
                paths = [path]
                self.dedup.insert_one({'_id': hash, 'paths':paths})

    def update_paths(self, an_id, paths):
        self.dedup.update_one({'_id': an_id}, {'$set': {'paths': paths}})


    def remove_if_others(self, *exclude_tests):
        updates = []
        def update_paths(an_id, paths):
            self.dedup.update_one({'_id': an_id}, {'$set': {'paths': paths}})
            
        def updated_paths(paths, test):
            if len(paths) > 1:
                remaining = [p for p in paths if not test(p)]
                if remaining and len(remaining) < len(paths):
                    for p in paths:
                        if test(p):
                            self._drop_file(p)
                    return remaining
            return None
                
        for known in self.dedup.find():
            paths = original = known['paths']
            changed = False

            for test in exclude_tests:
                updated = updated_paths(paths, test)
                if updated:
                    paths = updated
                    changed = True
            if changed:
                print('changed', original, 'to', paths)
                self.update_paths(known['_id'], paths)

    def limit_to_preferred(self):
        def get_preferred(paths):
            preferred = None
            for p in paths:
                if preferred:
                    self._drop_file(p)
                for pref in self._preferred_prefixes:
                    if p.startswith(pref):
                        preferred = p
                    else:
                        self._drop_file(p)
            return preferred

        for known in self.dedup.find():
            kid = known['_id']
            preferred = get_preferred(known['paths'])
            if preferred:
                self.update_paths(kid, [preferred])
    
    def clean_by_tests(self):
        contains_dropbox = lambda p: '/dropbox/' in p
        contains_sam_backup = lambda p: '/extra/samantha/' in p
        self.remove_if_others(contains_dropbox)

    def _extract_dirs(self, paths):
        return {dirname(p) for p in paths}

    def remaining_dirs(self):
        return reduce(lambda a,b: a | b, [self._extract_dirs(k['paths']) for k in self.dedup.find()], set())

    def first_cleanup(self):
        self.dedup.delete_many({})
        self.find_duplicates()
        self.clean_by_tests()
        self.limit_to_preferred()
        #self.remove_paths()

if __name__ == "__main__":
    cleaner = PDFCleaner('all_pdfs.txt')
    cleaner.dedup.delete_many({})
    cleaner.find_duplicates()
    cleaner.clean_by_tests()
    cleaner.limit_to_preferred()
    
    
