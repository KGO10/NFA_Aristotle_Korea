import pandas as pd
import re

def split_by_page(text_test):
    split_by_page = []
    max_page_numb = re.findall("\d+", text_test[-250:].split()[-1])[0]
    max_page_numb = int(max_page_numb)
    page_counter = 0
    while page_counter <= max_page_numb:
#        print(True)
        for i in range(max_page_numb+1):
#            print("page", i, "_PAGE_START_" + str(page_counter))
            search_start = re.search("_PAGE_START_" + str(page_counter), text_test)
#            print(search_start)
            if not pd.isna(search_start):
                page_X_start = search_start.start()
                search_end = re.search("_PAGE_END_" + str(page_counter), text_test)
                page_X_end = search_end.end()
                split_by_page.append(text_test[page_X_start:page_X_end])
                page_counter += 1
    return split_by_page

def determine_txt_segments(text, keywords, distance_threshold = 100, distance_interval = 100):
    compiled_patterns = [
    kw if hasattr(kw, "finditer") else re.compile(kw)
    for kw in keywords]
    # Keywords search in each doc for each datapoint
    finds = []
    for kw in compiled_patterns:
        for m in kw.finditer(text):
            start, end = m.start(), m.end()
            mid = start + (end - start) // 2
            finds.append({"keyword": kw.pattern, "start": start, "end": end, "mid": mid})
    if len(finds) > 0: 
        kw_finds_per_doc = pd.DataFrame(finds)    
        kw_finds_per_doc = kw_finds_per_doc.sort_values("mid").reset_index(drop = True)
        kw_finds_per_doc["distance"] = kw_finds_per_doc["mid"] - kw_finds_per_doc["mid"].shift(1)
        kw_finds_per_doc = kw_finds_per_doc[kw_finds_per_doc["distance"] <= distance_threshold]
        print("All finds for one doc, one datapoint, all keywords:\n", kw_finds_per_doc)
### Cluster creation of indexes that are either alone or still next to each other after removing rows where distance_threshold criteria was not met
        cluster = []
        cluster_collection = []
        print("Identifying clusters!")
        for i in kw_finds_per_doc.index:
            if len(cluster) == 0: ### This only initializes, adds first value to cluster
                cluster = [i]
            elif len(cluster) >= 1 and cluster[-1] == i-1: # if counter is same as index in filtered DF and cluster already has at least one val and the value of the previous index comes directly before the current index, then add to cluster
                cluster += [i]
            elif len(cluster) >= 1 and cluster[-1] != i-1: # same as above, but for scenario where previous index value does not come directly before current value. This marks the end of the cluster
                print("Cluster:", cluster)
                cluster_collection.append(cluster)
                cluster = [i] #and the beginning of the next cluster
            else: # for when i and the counter are not the same
                print("Unexpected scenario!")
        print("Clusters identified!")
### Cluster start and end point identification
        text_segment_indeces = []
        print("Selecting cluster start and end points!")
        for cluster in cluster_collection:
            if len(cluster) == 1:
                idx = cluster[0]
                df_cluster_selection = kw_finds_per_doc.loc[idx]
                cluster_location = int(df_cluster_selection.mid)
                cluster_start = cluster_location - distance_interval
                if cluster_start < 0:
                    cluster_start = 0
                cluster_end = cluster_location + distance_interval
                text_segment_indeces.append([cluster_start, cluster_end])
            elif len(cluster) > 1:
                idx_start_point = cluster[0]
                idx_end_point = cluster[-1]
                cluster_selection_start = kw_finds_per_doc.loc[idx_start_point].mid
                cluster_selection_end = kw_finds_per_doc.loc[idx_end_point].mid
                cluster_start = cluster_selection_start - distance_interval
                if cluster_start < 0:
                    cluster_start = 0
                cluster_end = cluster_selection_end + distance_interval
                text_segment_indeces.append([cluster_start, cluster_end])
                print("cluster_start", cluster_start, "cluster_end", cluster_end)
            else:
                print("Unexpected values!")
        print("Start and end point cluster selection done!")
    else:
        print("No kws found for given datapoint!")
        text_segment_indeces = pd.NA
    return text_segment_indeces
